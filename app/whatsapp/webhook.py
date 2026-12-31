"""

MALEKESA AGENT

Module:
    WhatsApp Webhook

File:
    app/whatsapp/webhook.py

Description:
    Secure Flask webhook for WhatsApp Cloud API integration.

Responsibilities:
    1. Verify Meta webhook subscription requests.
    2. Authenticate incoming requests using HMAC-SHA256.
    3. Reject unauthorized requests.
    4. Validate incoming JSON payloads.
    5. Extract incoming WhatsApp message events.
    6. Route incoming messages via app/whatsapp/messages.py.
    7. Provide a service health endpoint.
    8. Provide Telegram webhook endpoint.

"""

import os
import hmac
import hashlib
import logging
import json
import threading
import time
import urllib.request
import urllib.error

from flask import Flask, request, jsonify
import sqlite3
from contextlib import closing
from pathlib import Path

from app.whatsapp import approvals, handlers, media_worker, weekly
from app.whatsapp.client import WhatsAppAPIError, WhatsAppClient
from app.whatsapp.media import DOWNLOAD_DIR
from app.whatsapp.messages import MessageRoute, RoutingResult, normalize_phone, process_messages

class WebhookApp(Flask):
    def log_exception(self, exc_info):
        self.logger.error("Unhandled webhook error.")

app = WebhookApp(__name__)

from app.whatsapp.log_safety import configure_logging

configure_logging()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN")
APP_SECRET = os.getenv("META_APP_SECRET")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_AUTHORIZED_CHAT_ID = os.getenv("TELEGRAM_AUTHORIZED_CHAT_ID")

def verify_signature(payload: bytes, signature: str) -> bool:
    if not APP_SECRET or not signature:
        return False
    expected_signature = "sha256=" + hmac.new(
        APP_SECRET.encode("utf-8"),
        payload,
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(
        expected_signature.encode("utf-8"),
        signature.encode("utf-8")
    )

@app.route("/webhook", methods=["GET"])
def verify_webhook():
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")
    if not mode or not token or not challenge:
        logger.warning("Missing webhook verification parameters.")
        return "Missing verification parameters", 400
    if (
        mode == "subscribe"
        and VERIFY_TOKEN
        and hmac.compare_digest(
            token.encode("utf-8"),
            VERIFY_TOKEN.encode("utf-8")
        )
    ):
        logger.info("Meta webhook verified successfully.")
        return challenge, 200
    logger.warning("Webhook verification failed.")
    return "Forbidden", 403

@app.route("/webhook", methods=["POST"])
def receive_webhook():
    signature = request.headers.get("X-Hub-Signature-256", "")
    payload = request.get_data(cache=True)
    if not verify_signature(payload, signature):
        logger.warning("Invalid webhook signature.")
        return jsonify({"error": "Invalid signature"}), 401
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        logger.warning("Invalid JSON payload received.")
        return jsonify({"error": "Invalid JSON payload"}), 400
    logger.info("WhatsApp webhook event received.")
    if data.get("object") != "whatsapp_business_account":
        logger.warning("Unsupported webhook object.")
        return jsonify({"error": "Unsupported webhook object"}), 400
    entries = data.get("entry", [])
    if not isinstance(entries, list):
        logger.warning("Invalid entry format.")
        return jsonify({"error": "Invalid entry format"}), 400
    failed = False
    for result in process_messages(data):
        logger.info("Incoming WhatsApp message received. Type: %s", result.message.message_type.value)
        try:
            dispatch_reply(result)
        except (WhatsAppAPIError, ValueError, sqlite3.Error, OSError):
            logger.error("WhatsApp reply dispatch failed.")
            failed = True
    if failed:
        return jsonify({"error": "Reply dispatch failed"}), 503
    return jsonify({"status": "EVENT_RECEIVED"}), 200

def dispatch_reply(result: RoutingResult) -> None:
    if result.route == MessageRoute.UNAUTHORIZED:
        return
    message = result.message
    recipient = normalize_phone(message.sender)
    if not handlers.normalize_phone_number(recipient):
        return
    db_path = app.config.get("WHATSAPP_DB_PATH", handlers.DEFAULT_DB_PATH)
    if result.route in (MessageRoute.PDF, MessageRoute.OCR):
        media_worker.enqueue(message, db_path)
        return
    if result.route == MessageRoute.COMMAND:
        command = " ".join(handlers.normalize_command(message.text or "").split())
        if command in ("REPORT THIS WEEK", "SEMAINE"):
            if recipient != approvals.owner_phone():
                return
            if message.phone_number_id and message.phone_number_id != os.getenv("WHATSAPP_PHONE_NUMBER_ID"):
                return
            reply = weekly.weekly_report()
        elif command in ("SOLDE", "STATUT"):
            if recipient != approvals.owner_phone():
                return
            if message.phone_number_id and message.phone_number_id != os.getenv("WHATSAPP_PHONE_NUMBER_ID"):
                return
            reply = weekly.solde_report() if command == "SOLDE" else weekly.statut_report()
        elif command in ("YES", "NO"):
            if message.phone_number_id and message.phone_number_id != os.getenv("WHATSAPP_PHONE_NUMBER_ID"):
                return
            with closing(media_worker.connect(db_path)) as db:
                reply = approvals.decide(db, message)
        else:
            reply = handlers.handle_command(message.text or "").response
    else:
        reply = result.response
    if not reply:
        return
    if not handlers.register_message(message.message_id, recipient, db_path):
        return
    try:
        with WhatsAppClient() as client:
            response = client.send_text_message(recipient, reply)
            sent = response.get("messages") if isinstance(response, dict) else None
            if not (isinstance(sent, list) and sent and isinstance(sent[0], dict) and sent[0].get("id")):
                raise WhatsAppAPIError("Missing outbound message ID.")
    except (WhatsAppAPIError, ValueError, OSError):
        with closing(sqlite3.connect(db_path, timeout=10)) as connection:
            connection.execute("DELETE FROM processed_messages WHERE message_id = ?", (message.message_id,))
            connection.commit()
        raise

def send_telegram_message(chat_id, text):
    if not TELEGRAM_BOT_TOKEN:
        logger.warning("TELEGRAM_BOT_TOKEN not set")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": text[:4000]}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15):
            return True
    except Exception as e:
        logger.warning(f"Telegram send failed: {type(e).__name__}")
        return False

def download_telegram_file(file_id):
    import ssl, urllib.parse
    ctx = ssl._create_unverified_context()
    q = urllib.parse.urlencode({"file_id": file_id})
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getFile?{q}"
    with urllib.request.urlopen(url, timeout=30, context=ctx) as r:
        data = json.loads(r.read().decode())
    if not data.get("ok"):
        raise RuntimeError(f"getFile failed: {data.get('description')}")
    file_path = data["result"]["file_path"]
    dl_url = f"https://api.telegram.org/file/bot{TELEGRAM_BOT_TOKEN}/{file_path}"
    with urllib.request.urlopen(dl_url, timeout=60, context=ctx) as r:
        return r.read()


_ocr_lock = threading.Lock()
_state_lock = threading.Lock()
_processing = set()
_completed = {}
_busy_files = set()


def _start_document(chat_id, update_id, document):
    file_key = ("file", document.get("file_unique_id") or document.get("file_id"))
    keys = {file_key}
    if update_id is not None:
        keys.add(("update", update_id))

    with _state_lock:
        now = time.monotonic()
        for key, timestamp in list(_completed.items()):
            if now - timestamp >= 600:
                del _completed[key]
        if any(key in _processing or key in _completed for key in keys):
            return
        if not _ocr_lock.acquire(blocking=False):
            if update_id is not None:
                _completed[("update", update_id)] = now
            if file_key in _busy_files:
                return
            _busy_files.add(file_key)
            try:
                threading.Thread(target=send_telegram_message, daemon=True,
                                 args=(chat_id, "OCR deja en cours, patiente...")).start()
            except RuntimeError as exc:
                logger.warning("Telegram notice failed (%s)", type(exc).__name__)
            return
        _processing.update(keys)
    try:
        threading.Thread(target=_process_document, daemon=True,
                         args=(chat_id, document, keys)).start()
    except Exception as exc:
        _finish_document(keys, False)
        logger.warning("Telegram thread failed (%s)", type(exc).__name__)


def _finish_document(keys, success):
    with _state_lock:
        _processing.difference_update(keys)
        now = time.monotonic()
        for key in keys:
            if success or key[0] == "update":
                _completed[key] = now
        _busy_files.clear()
        _ocr_lock.release()


def _process_document(chat_id, document, keys):
    success = False
    try:
        content = download_telegram_file(document["file_id"])
        digest = hashlib.sha256(content).hexdigest()
        hash_key = ("sha256", digest)
        with _state_lock:
            if hash_key in _processing or hash_key in _completed:
                return
            keys.add(hash_key)
            _processing.add(hash_key)
        path = Path(DOWNLOAD_DIR) / f"{digest}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        del content
        send_telegram_message(chat_id, "OCR en cours")
        parsed = media_worker.parse_file(path, telegram=True)
        pages = parsed["pages"]
        failed = parsed.get("failed_pages", [])
        skipped = parsed.get("skipped_pages", [])
        if failed or skipped:
            reply = (f"PDF reçu ({pages} pages). Qualité OCR faible ou analyse incomplète. "
                     f"Validation manuelle nécessaire. OCR réussi : {parsed['ocr_pages']}/{pages}.")
            if failed:
                reply += "\nPages en échec : " + ", ".join(map(str, failed))
            if skipped:
                reply += "\nPages non traitées : " + ", ".join(map(str, skipped))
            success = send_telegram_message(chat_id, reply) is not False
            return
        ocr = f"oui ({parsed['ocr_pages']}/{pages} pages)" if parsed["ocr_used"] else "non"
        preview = parsed["text_preview"]
        if not preview.strip():
            preview = "(aucun texte trouve)"
        reply = (
            f"Downloaded: {document.get('file_name', 'document')}\nPages: {pages}\n"
            f"OCR: {ocr}\nCharacters: {parsed['characters']}\nPreview:\n{preview}"
        )
        if parsed.get("invoice"):
            reply += "\nInvoice: " + json.dumps(parsed["invoice"], ensure_ascii=False)
        for offset in range(0, len(reply), 3500):
            if send_telegram_message(chat_id, reply[offset:offset + 3500]) is False:
                return
        success = True
    except Exception as exc:
        logger.warning("Telegram PDF failed (%s)", type(exc).__name__)
        send_telegram_message(chat_id, f"PDF failed: {type(exc).__name__}")
    finally:
        _finish_document(keys, success)


@app.route("/telegram", methods=["POST"])
def telegram_webhook():
    data = request.get_json(silent=True) or {}
    message = data.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    text = message.get("text") or ""
    document = message.get("document")
    if not chat_id:
        return jsonify({"ok": True}), 200
    if TELEGRAM_AUTHORIZED_CHAT_ID and str(chat_id) != TELEGRAM_AUTHORIZED_CHAT_ID.strip():
        logger.warning("Telegram unauthorized chat blocked.")
        return jsonify({"ok": True}), 200
    if text.startswith("/start"):
        send_telegram_message(chat_id, f"Malekesa Agent is live on Telegram boss\nYour chat ID is: {chat_id}\nNow send me a PDF or type balance")
    elif document:
        _start_document(chat_id, data.get('update_id'), document)
    elif text:
        reply = None
        command = handlers.normalize_command(text)
        if command == "SOLDE":
            reply = weekly.solde_report()
        elif command == "STATUT":
            reply = weekly.statut_report()
        elif command in ("SEMAINE", "REPORT THIS WEEK"):
            reply = weekly.weekly_report()
        else:
            try:
                reply = handlers.handle_command(text).response
            except Exception:
                reply = None
        if reply:
            send_telegram_message(chat_id, reply)
        else:
            send_telegram_message(chat_id, f"Malekesa received: {text}")
    else:
        send_telegram_message(chat_id, "Malekesa received your message")
    return jsonify({"ok": True}), 200

@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "healthy",
        "service": "Malekesa Agent",
        "module": "WhatsApp Webhook"
    }), 200
