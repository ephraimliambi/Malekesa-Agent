"""Persistent WhatsApp media queue. Run with python -m app.whatsapp.media_worker."""
import gc
import hashlib
import json
import logging
import os
import sqlite3
import time
import tempfile
from statistics import mean
from contextlib import closing
from dataclasses import asdict
from functools import cache
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

from . import approvals
from .ocr_quality import assess
from .client import WhatsAppAPIError, WhatsAppClient
from .handlers import DEFAULT_DB_PATH
from .media import DOWNLOAD_DIR, MediaError, MediaTransferError, download_media
from .messages import IncomingMessage, MessageType, is_authorized, normalize_phone

from app.whatsapp.log_safety import configure_logging

configure_logging()
MAX_ATTEMPTS = 5
LEASE_SECONDS = 300
logger = logging.getLogger(__name__)


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("""
        CREATE TABLE IF NOT EXISTS media_jobs (
            id TEXT PRIMARY KEY, payload TEXT NOT NULL,
            stage TEXT NOT NULL DEFAULT 'download',
            path TEXT, summary TEXT, attempts INTEGER NOT NULL DEFAULT 0,
            due REAL NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 0,
            error TEXT
        )
    """)
    return db


def enqueue(message, db_path=DEFAULT_DB_PATH):
    with closing(connect(db_path)) as db:
        db.execute("""
            INSERT INTO media_jobs(id, payload) VALUES (?, ?)
            ON CONFLICT(id) DO NOTHING
        """, (message.message_id, json.dumps(asdict(message))))


@cache
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def _ocr_image(image):
    try:
        import numpy as np
        image.thumbnail((1400, 1400))
        with image.convert("RGB") as rgb:
            array = np.asarray(rgb)
        try:
            results, _ = _ocr_engine()(array)
        finally:
            del array
        return [(item[1], float(item[2])) for item in results or []]
    except Exception as exc:
        logger.warning("Image OCR failed (%s)", type(exc).__name__)
        return []


def _ocr_page(page):
    items = []
    incomplete = False
    try:
        for img in page.images:
            with closing(img.image) as image:
                words = _ocr_image(image)
                incomplete |= not words
                items.extend(words)
            del image, img
    except Exception as exc:
        incomplete = True
        logger.warning("PDF OCR failed (%s)", type(exc).__name__)
    finally:
        gc.collect()
    result = assess("\n".join(t for t, _ in items).strip(),
                    100 * mean(c for _, c in items) if items else None)
    if incomplete:
        result["passed"] = False
        result["reasons"].append("incomplete")
    return result


def _save_audit(path, pages):
    # Private download directory. Never include raw rejected text in replies or job summaries.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as out:
        json.dump(pages, out, ensure_ascii=False)
    os.replace(out.name, path.with_suffix(".ocr.json"))


def parse_file(path, message_text="", *, telegram=False):
    """Extract invoice data from native PDF text or scanned media."""
    if path.suffix == ".pdf":
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != path.stem:
                raise ValueError("Saved PDF changed")
            stream.seek(0)
            pdf = PdfReader(stream, strict=True)
            if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 200:
                raise ValueError("Unsupported PDF")
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
            use_ocr = len(text.strip()) < 50
            pages, failed, skipped = [], [], []
            if use_ocr:
                setting = "TELEGRAM_OCR_MAX_PAGES" if telegram else "MEDIA_OCR_MAX_PAGES"
                try:
                    limit = max(1, int(os.getenv(setting, "5")))
                except ValueError:
                    limit = 5
                pages = [_ocr_page(pdf.pages[i]) for i in range(min(limit, len(pdf.pages)))]
                _save_audit(path, pages)
                failed = [i for i, page in enumerate(pages, 1) if not page["passed"]]
                skipped = list(range(len(pages) + 1, len(pdf.pages) + 1))
                text = "\n".join(page["text"] for page in pages if page["text"])
            safe = not failed and not skipped
            return {"pages": len(pdf.pages), "characters": len(text),
                    "ocr_used": use_ocr, "ocr_pages": len(pages) - len(failed),
                    "failed_pages": failed, "skipped_pages": skipped,
                    "text_preview": "" if not safe else (text if telegram else text[:2000]),
                    "invoice": approvals.extract_invoice(text, message_text) if safe else None}

    expected = {".jpg": "JPEG", ".png": "PNG"}[path.suffix]
    with Image.open(path, formats=[expected]) as image:
        if image.width * image.height > 25000000 or getattr(image, 'n_frames', 1) != 1:
            raise ValueError("Unsupported image")
        image.verify()
    with Image.open(path, formats=[expected]) as image:
        summary = {"width": image.width, "height": image.height}
        image.load()
        items = _ocr_image(image)
        text = "\n".join(t for t, _ in items).strip()
        page = assess(text, 100 * mean(c for _, c in items) if items else None)
        _save_audit(path, [page])
        if page["passed"]:
            summary["text_preview"] = text[:2000]
            summary["invoice"] = approvals.extract_invoice(text, message_text)
        return summary


def advance(job, client, directory, db):
    data = json.loads(job["payload"])
    data["message_type"] = MessageType(data["message_type"])
    message = IncomingMessage(**data)
    path, summary = job["path"], job["summary"]
    if not is_authorized(message.sender) or (
        message.phone_number_id and message.phone_number_id != client.phone_number_id
    ):
        return "blocked", path, summary

    if job["stage"] == "download":
        try:
            path = download_media(client, message, directory=directory)
        except MediaError as exc:
            if (isinstance(exc, MediaTransferError)
                    or exc.status_code in (401, 403, 408, 429)
                    or (exc.status_code or 0) >= 500):
                raise
            return "reject", None, None
        return "parse", str(path), None

    if job["stage"] == "parse":
        try:
            message_text = "\n".join(filter(None, (message.text, message.caption)))
            summary = json.dumps(parse_file(Path(path), message_text))
        except FileNotFoundError:
            return "download", None, None
        except PermissionError:
            raise
        except Exception:
            # Parsers raise various exceptions on malformed untrusted data.
            return "reject", path, None
        return "notify", path, summary

    rejected = job["stage"] == "reject"
    reply = ("Fichier illisible ou non pris en charge. Veuillez le renvoyer."
             if rejected else "Fichier reçu et enregistré. Aucune écriture financière créée.")
    recipient = normalize_phone(message.sender)
    parsed = json.loads(summary) if summary else {}
    invoice = parsed.get("invoice")
    if invoice:
        recipient = approvals.owner_phone()
        if not recipient:
            raise ValueError("Missing authorized owner")
        reply = approvals.reserve(db, Path(path).stem, job["id"], invoice, recipient)
        if reply in ("waiting", "duplicate"):
            return reply, path, summary
    elif "pages" in parsed:
        reply = "PDF saved. Could not verify supplier, date and amount. No entry created."
    result = client.send_text_message(recipient, reply)
    sent = result.get("messages") if isinstance(result, dict) else None
    if not (isinstance(sent, list) and sent and isinstance(sent[0], dict) and sent[0].get("id")):
        raise WhatsAppAPIError("Missing outbound message ID")
    if invoice:
        db.execute("""UPDATE invoice_reviews SET state='pending', prompted=?
                      WHERE job=? AND state='sending'""", (int(time.time()), job["id"]))
    return ("rejected" if rejected else "done"), path, summary


def run_one(client, db_path=DEFAULT_DB_PATH, directory=DOWNLOAD_DIR, *, now=None):
    """Lease one due stage. A crashed worker's lease expires automatically."""
    start = time.time() if now is None else now
    with closing(connect(db_path)) as db:
        job = db.execute("""
            UPDATE media_jobs SET due=?, version=version+1, attempts=attempts+1
            WHERE id=(SELECT id FROM media_jobs
                      WHERE stage IN ('download','parse','notify','reject') AND due<=?
                      ORDER BY due, rowid LIMIT 1)
            RETURNING *
        """, (start + LEASE_SECONDS, start)).fetchone()
        if job is None:
            return False
        key = (job["id"], job["version"])
        try:
            stage, path, summary = advance(job, client, directory, db)
        except Exception as exc:
            attempts = job["attempts"]
            stage = "failed" if attempts >= MAX_ATTEMPTS else job["stage"]
            due = (time.time() if now is None else now) + 30 * 2 ** (attempts - 1)
            if stage == "failed" and job["stage"] == "notify":
                approvals.initialize(db)
                db.execute("DELETE FROM invoice_reviews WHERE job=? AND state='sending'", (job["id"],))
            logger.warning("Media stage %s failed (%s)", job["stage"], type(exc).__name__)
            db.execute("""
                UPDATE media_jobs SET stage=?, error=?, due=?
                WHERE id=? AND version=?
            """, (stage, type(exc).__name__, due, *key))
        else:
            if stage == "waiting":
                db.execute("UPDATE media_jobs SET due=?, attempts=0 WHERE id=? AND version=?",
                           (start + 10, *key))
                return True
            db.execute("""
                UPDATE media_jobs SET stage=?, path=?, summary=?, attempts=0, due=0, error=NULL
                WHERE id=? AND version=?
            """, (stage, path, summary, *key))
        return True


if __name__ == "__main__":
    with WhatsAppClient() as client:
        while True:
            if not run_one(client):
                time.sleep(2)
