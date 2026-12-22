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
import urllib.request
import urllib.error

from flask import Flask, request, jsonify
import sqlite3
from contextlib import closing

from app.whatsapp import approvals, handlers, media_worker, weekly
from app.whatsapp.client import WhatsAppAPIError, WhatsAppClient
from app.whatsapp.messages import MessageRoute, RoutingResult, normalize_phone, process_messages

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

class WebhookApp(Flask):
    def log_exception(self, exc_info):
        # Flask's default exception logger includes raw exception text.
        self.logger.error("Unhandled webhook error.")

app = WebhookApp(__name__)

from app.whatsapp.log_safety import configure_logging

configure_logging()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN")
APP_SECRET = os.getenv("META_APP_SECRET")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# --------------------------------------------------
# SECURITY: VERIFY META SIGNATURE
# --------------------------------------------------

def verify_signature(payload: bytes, signature: str) -> bool:
    """
    Verify incoming webhook requests using Meta's
    X-Hub-Signature-256 header.
    """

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

# --------------------------------------------------
# WEBHOOK VERIFICATION (GET)
# --------------------------------------------------

@app.route("/webhook", methods=["GET"])
def verify_webhook():

    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    # Validate required verification parameters
    if not mode or not token or not challenge:

        logger.warning(
            "Missing webhook verification parameters."
        )

        return "Missing verification parameters", 400

    # Verify Meta subscription request
    if (
        mode == "subscribe"
        and VERIFY_TOKEN
        and hmac.compare_digest(
            token.encode("utf-8"),
            VERIFY_TOKEN.encode("utf-8")
        )
    ):

        logger.info(
            "Meta webhook verified successfully."
        )

        return challenge, 200

    logger.warning("Webhook verification failed.")

    return "Forbidden", 403

# --------------------------------------------------
# RECEIVE WHATSAPP EVENTS (POST)
# --------------------------------------------------

@app.route("/webhook", methods=["POST"])
def receive_webhook():

    signature = request.headers.get(
        "X-Hub-Signature-256",
        ""
    )

    payload = request.get_data(cache=True)

    # --------------------------------------------------
    # 1. SECURITY VERIFICATION
    # --------------------------------------------------

    if not verify_signature(payload, signature):

        logger.warning("Invalid webhook signature.")

        return jsonify({
            "error": "Invalid signature"
        }), 401

    # --------------------------------------------------
    # 2. PARSE INCOMING JSON
    # --------------------------------------------------

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        logger.warning("Invalid JSON payload received.")

        return jsonify({
            "error": "Invalid JSON payload"
        }), 400

    logger.info("WhatsApp webhook event received.")

    # --------------------------------------------------
    # 3. VERIFY WHATSAPP OBJECT
    # --------------------------------------------------

    if data.get("object") != "whatsapp_business_account":

        logger.warning("Unsupported webhook object.")

        return jsonify({
            "error": "Unsupported webhook object"
        }), 400

    # --------------------------------------------------
    # 4. EXTRACT INCOMING EVENTS
    # --------------------------------------------------

    entries = data.get("entry", [])

    if not isinstance(entries, list):

        logger.warning("Invalid entry format.")

        return jsonify({
            "error": "Invalid entry format"
        }), 400

    failed = False
    for result in process_messages(data):
        logger.info("Incoming WhatsApp message received. Type: %s",
                    result.message.message_type.value)
        try:
            dispatch_reply(result)
        except (WhatsAppAPIError, ValueError, sqlite3.Error, OSError):
            logger.error("WhatsApp reply dispatch failed.")
            failed = True

    if failed:
        return jsonify({"error": "Reply dispatch failed"}), 503

    # --------------------------------------------------
    # 6. ACKNOWLEDGE EVENT
    # --------------------------------------------------

    return jsonify({
        "status": "EVENT_RECEIVED"
    }), 200

# --------------------------------------------------
# OUTBOUND REPLIES
# --------------------------------------------------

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
            if not (isinstance(sent, list) and sent and isinstance(sent[0], dict)
                    and sent[0].get("id")):
                raise WhatsAppAPIError("Missing outbound message ID.")
    except (WhatsAppAPIError, ValueError, OSError):
        # Allow webhook redelivery to retry only the failed message.
        with closing(sqlite3.connect(db_path, timeout=10)) as connection:
            connection.execute(
                "DELETE FROM processed_messages WHERE message_id = ?",
                (message.message_id,),
            )
            connection.commit()
        raise

# --------------------------------------------------
# TELEGRAM WEBHOOK
# --------------------------------------------------

def send_telegram_message(chat_id, text):
    if not TELEGRAM_BOT_TOKEN:
        logger.warning("TELEGRAM_BOT_TOKEN not set")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
    except (urllib.error.URLError, OSError) as e:
        logger.warning("Telegram send failed.")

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

    if text.startswith("/start"):
        send_telegram_message(chat_id, f"Malekesa Agent is live on Telegram boss\nYour chat ID is: {chat_id}\nNow send me a PDF or type balance")
    elif document:
        file_name = document.get("file_name", "document")
        send_telegram_message(chat_id, f"PDF received: {file_name}\nProcessing Malekesa brain next step...")
    elif text:
        send_telegram_message(chat_id, f"Malekesa received: {text}")
    else:
        send_telegram_message(chat_id, "Malekesa received your message")

    return jsonify({"ok": True}), 200

# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.route("/health", methods=["GET"])
def health_check():

    return jsonify({
        "status": "healthy",
        "service": "Malekesa Agent",
        "module": "WhatsApp Webhook"
    }), 200