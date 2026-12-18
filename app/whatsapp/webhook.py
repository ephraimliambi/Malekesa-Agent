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

"""

import os
import hmac
import hashlib
import logging

from flask import Flask, request, jsonify
from app.whatsapp.messages import process_messages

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
                message_id = message.get("id")
                message_type = message.get("type")

                logger.info(
                    "Incoming WhatsApp message received. "
                    "Type: %s",
                    message_type
                )

                # Message processing will be connected
                # to app/whatsapp/messages.py during
                # the next integration stage.

    # --------------------------------------------------
    # 5. ROUTE MESSAGES VIA messages.py
    # --------------------------------------------------
    # Classification only — no financial operations
    # are executed at this stage.
    # data is the validated JSON payload.

    routing_results = process_messages(data)

    for result in routing_results:
        logger.info(
            "Incoming WhatsApp message routed to: %s",
            result.route
        )

    # --------------------------------------------------
    # 6. ACKNOWLEDGE EVENT
    # --------------------------------------------------

    return jsonify({
        "status": "EVENT_RECEIVED"
    }), 200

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