import os
import hmac
import hashlib
import logging

from flask import Flask, request, jsonify

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN")
APP_SECRET = os.getenv("META_APP_SECRET")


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

    return hmac.compare_digest(expected_signature, signature)


# --------------------------------------------------
# WEBHOOK VERIFICATION (GET)
# --------------------------------------------------

@app.route("/webhook", methods=["GET"])
def verify_webhook():

    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and VERIFY_TOKEN and hmac.compare_digest(
        token or "", VERIFY_TOKEN
    ):
        logger.info("Meta webhook verified successfully.")

        return challenge, 200

    logger.warning("Webhook verification failed.")

    return "Forbidden", 403


# --------------------------------------------------
# RECEIVE WHATSAPP EVENTS (POST)
# --------------------------------------------------

@app.route("/webhook", methods=["POST"])
def receive_webhook():

    signature = request.headers.get("X-Hub-Signature-256", "")

    payload = request.get_data(cache=True)

    # Security verification
    if not verify_signature(payload, signature):
        logger.warning("Invalid webhook signature.")
        return jsonify({"error": "Invalid signature"}), 401

    # Parse incoming JSON
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON payload"}), 400

    logger.info("WhatsApp webhook event received.")

    # Verify WhatsApp object
    if data.get("object") != "whatsapp_business_account":
        return jsonify({"error": "Unsupported webhook object"}), 400

    # Extract incoming events
    entries = data.get("entry", [])

    if not isinstance(entries, list):
        return jsonify({"error": "Invalid entry format"}), 400

    for entry in entries:

        if not isinstance(entry, dict):
            continue

        changes = entry.get("changes", [])

        if not isinstance(changes, list):
            continue

        for change in changes:

            if not isinstance(change, dict):
                continue

            value = change.get("value", {})

            if not isinstance(value, dict):
                continue

            messages = value.get("messages", [])

            if not isinstance(messages, list):
                continue

            for message in messages:

                if not isinstance(message, dict):
                    continue

                sender = message.get("from")
                message_type = message.get("type")

                logger.info(
                    "Incoming WhatsApp message received. "
                    "Type: %s",
                    message_type
                )

                # Message processing will be connected
                # to handlers.py in the next integration stage.

    return jsonify({"status": "EVENT_RECEIVED"}), 200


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