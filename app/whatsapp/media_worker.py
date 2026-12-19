"""Persistent WhatsApp media queue. Run with python -m app.whatsapp.media_worker."""
import json
import logging
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

from .client import WhatsAppAPIError, WhatsAppClient
from .handlers import DEFAULT_DB_PATH
from .media import DOWNLOAD_DIR, MediaError, MediaTransferError, download_media
from .messages import IncomingMessage, MessageType, is_authorized, normalize_phone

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


def parse_file(path):
    """Inspect saved content without performing financial extraction."""
    if path.suffix == ".pdf":
        with path.open("rb") as stream:
            pdf = PdfReader(stream, strict=True)
            if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 200:
                raise ValueError("Unsupported PDF")
            characters = sum(len(page.extract_text() or "") for page in pdf.pages)
            return {"pages": len(pdf.pages), "characters": characters}

    expected = {".jpg": "JPEG", ".png": "PNG"}[path.suffix]
    with Image.open(path, formats=[expected]) as image:
        if image.width * image.height > 25000000 or getattr(image, 'n_frames', 1) != 1:
            raise ValueError("Unsupported image")
        image.verify()
    with Image.open(path, formats=[expected]) as image:
        image.load()
        return {"width": image.width, "height": image.height}


def advance(job, client, directory):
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
            summary = json.dumps(parse_file(Path(path)))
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
    result = client.send_text_message(normalize_phone(message.sender), reply)
    sent = result.get("messages") if isinstance(result, dict) else None
    if not (isinstance(sent, list) and sent and isinstance(sent[0], dict) and sent[0].get("id")):
        raise WhatsAppAPIError("Missing outbound message ID")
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
            stage, path, summary = advance(job, client, directory)
        except Exception as exc:
            attempts = job["attempts"]
            stage = "failed" if attempts >= MAX_ATTEMPTS else job["stage"]
            due = (time.time() if now is None else now) + 30 * 2 ** (attempts - 1)
            logger.warning("Media stage %s failed (%s)", job["stage"], type(exc).__name__)
            db.execute("""
                UPDATE media_jobs SET stage=?, error=?, due=?
                WHERE id=? AND version=?
            """, (stage, type(exc).__name__, due, *key))
        else:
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
