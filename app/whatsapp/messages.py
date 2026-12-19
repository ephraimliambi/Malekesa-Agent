"""
MALEKESA AGENT
Module: WhatsApp Incoming Message Processing
File: app/whatsapp/messages.py

Responsibilities:
    - Extract incoming WhatsApp messages.
    - Validate required message fields.
    - Identify message types.
    - Extract text and media metadata.
    - Verify authorized senders.
    - Route messages to the appropriate processing category.

This module does not perform financial transactions,
download media or send WhatsApp messages.
"""
import logging
import os
from dataclasses import dataclass
from enum import Enum
from typing import Any
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / '.env')

logger = logging.getLogger(__name__)

# ============================================================
# 0. AUTHORIZED SENDERS
# ============================================================

def normalize_phone(phone: str) -> str:
    phone = phone.strip().replace(" ", "").replace("+", "")
    if phone.startswith("0") and len(phone) == 10:
        if phone.startswith("07"):
            phone = "256" + phone[1:]
        elif phone.startswith("08") or phone.startswith("09"):
            phone = "243" + phone[1:]
    return phone

AUTHORIZED_PHONES_RAW = os.getenv("AUTHORIZED_WHATSAPP_PHONES", "")

AUTHORIZED_PHONES = {
    normalize_phone(p) for p in AUTHORIZED_PHONES_RAW.split(",") if p.strip()
}

def is_authorized(sender: str) -> bool:
    return normalize_phone(sender) in AUTHORIZED_PHONES

# ============================================================
# 1. MESSAGE TYPES
# ============================================================

class MessageType(str, Enum):
    TEXT = "text"
    DOCUMENT = "document"
    IMAGE = "image"
    UNSUPPORTED = "unsupported"

# ============================================================
# 2. MESSAGE ROUTES
# ============================================================

class MessageRoute(str, Enum):
    COMMAND = "command"
    PDF = "pdf"
    OCR = "ocr"
    FALLBACK = "fallback"
    UNAUTHORIZED = "unauthorized"

# ============================================================
# 3. FRENCH FALLBACK RESPONSES
# ============================================================

UNSUPPORTED_MESSAGE_RESPONSE = (
    "Bonjour, MALEKESA AGENT accepte actuellement "
    "les messages texte, les documents PDF et les images."
)

UNSUPPORTED_DOCUMENT_RESPONSE = (
    "Format de document non pris en charge. "
    "Veuillez envoyer votre fiche financière au format PDF."
)

INVALID_MEDIA_RESPONSE = (
    "Impossible de traiter ce fichier. "
    "Veuillez le renvoyer."
)

UNAUTHORIZED_RESPONSE = (
    "Désolé, cet agent MALEKESA est privé et réservé "
    "aux utilisateurs autorisés."
)

# ============================================================
# 4. MESSAGE DATA MODEL
# ============================================================

@dataclass(frozen=True, slots=True)
class IncomingMessage:
    sender: str
    message_id: str
    message_type: MessageType

    timestamp: str | None = None
    text: str | None = None

    media_id: str | None = None
    mime_type: str | None = None
    filename: str | None = None
    caption: str | None = None
    sha256: str | None = None

    original_type: str | None = None
    phone_number_id: str | None = None

# ============================================================
# 5. ROUTING RESULT DATA MODEL
# ============================================================

@dataclass(frozen=True, slots=True)
class RoutingResult:
    message: IncomingMessage
    route: MessageRoute
    response: str | None = None

# ============================================================
# 6. VALIDATION HELPERS
# ============================================================

def _optional_string(value: Any) -> str | None:
    """
    Return a non-empty string or None.
    """

    if isinstance(value, str) and value.strip():
        return value.strip()

    return None

def _as_dict(value: Any) -> dict:
    """
    Safely return a dictionary.
    """

    return value if isinstance(value, dict) else {}

def _as_list(value: Any) -> list:
    """
    Safely return a list.
    """

    return value if isinstance(value, list) else []

# ============================================================
# 7. IDENTIFY MESSAGE TYPE
# ============================================================

def identify_message_type(value: Any) -> MessageType:
    """
    Convert a WhatsApp message type into an internal type.
    """

    if value == "text":
        return MessageType.TEXT

    if value == "document":
        return MessageType.DOCUMENT

    if value == "image":
        return MessageType.IMAGE

    return MessageType.UNSUPPORTED

# ============================================================
# 8. PARSE AN INDIVIDUAL MESSAGE
# ============================================================

def parse_message(
    raw_message: dict,
    phone_number_id: str | None = None,
) -> IncomingMessage | None:
    """
    Convert a raw WhatsApp message into an IncomingMessage.

    Invalid messages are rejected without crashing
    the webhook processing pipeline.
    """

    if not isinstance(raw_message, dict):
        return None

    sender = _optional_string(raw_message.get("from"))
    message_id = _optional_string(raw_message.get("id"))
    original_type = _optional_string(raw_message.get("type"))
    timestamp = _optional_string(raw_message.get("timestamp"))

    # Required message fields
    if not sender or not message_id or not original_type:
        logger.warning(
            "Incoming message rejected: missing required fields."
        )
        return None

    # WhatsApp sender identifiers must contain ASCII digits.
    if not sender.isascii() or not sender.isdigit():
        logger.warning(
            "Incoming message rejected: invalid sender."
        )
        return None

    message_type = identify_message_type(original_type)

    text = None
    media_id = None
    mime_type = None
    filename = None
    caption = None
    sha256 = None

    # --------------------------------------------------------
    # TEXT MESSAGE
    # --------------------------------------------------------

    if message_type == MessageType.TEXT:

        text_data = _as_dict(raw_message.get("text"))

        text = _optional_string(text_data.get("body"))

        if not text:
            logger.warning(
                "Incoming text message rejected: empty body."
            )
            return None

    # --------------------------------------------------------
    # DOCUMENT MESSAGE
    # --------------------------------------------------------

    elif message_type == MessageType.DOCUMENT:

        document = _as_dict(raw_message.get("document"))

        media_id = _optional_string(document.get("id"))
        mime_type = _optional_string(document.get("mime_type"))
        filename = _optional_string(document.get("filename"))
        caption = _optional_string(document.get("caption"))
        sha256 = _optional_string(document.get("sha256"))

    # --------------------------------------------------------
    # IMAGE MESSAGE
    # --------------------------------------------------------

    elif message_type == MessageType.IMAGE:

        image = _as_dict(raw_message.get("image"))

        media_id = _optional_string(image.get("id"))
        mime_type = _optional_string(image.get("mime_type"))
        caption = _optional_string(image.get("caption"))
        sha256 = _optional_string(image.get("sha256"))

    # --------------------------------------------------------
    # RETURN NORMALIZED MESSAGE
    # --------------------------------------------------------

    return IncomingMessage(
        sender=sender,
        message_id=message_id,
        message_type=message_type,
        timestamp=timestamp,
        text=text,
        media_id=media_id,
        mime_type=mime_type,
        filename=filename,
        caption=caption,
        sha256=sha256,
        original_type=original_type,
        phone_number_id=phone_number_id,
    )

# ============================================================
# 9. EXTRACT MESSAGES FROM WEBHOOK PAYLOAD
# ============================================================

def extract_messages(payload: dict) -> list[IncomingMessage]:
    """
    Extract all incoming messages from a Meta webhook payload.

    Supports multiple entries, changes and messages.

    Delivery status events are ignored.
    """

    extracted_messages: list[IncomingMessage] = []

    if not isinstance(payload, dict):
        return extracted_messages

    if payload.get("object") != "whatsapp_business_account":
        return extracted_messages

    entries = _as_list(payload.get("entry"))

    for raw_entry in entries:

        entry = _as_dict(raw_entry)
        changes = _as_list(entry.get("changes"))

        for raw_change in changes:

            change = _as_dict(raw_change)

            if change.get("field") != "messages":
                continue

            value = _as_dict(change.get("value"))
            metadata = _as_dict(value.get("metadata"))

            phone_number_id = _optional_string(
                metadata.get("phone_number_id")
            )

            raw_messages = _as_list(value.get("messages"))

            for raw_message in raw_messages:

                message = parse_message(
                    raw_message,
                    phone_number_id=phone_number_id,
                )

                if message is not None:
                    extracted_messages.append(message)

    return extracted_messages

# ============================================================
# 10. VALIDATE PDF DOCUMENT METADATA
# ============================================================

def is_pdf_document(message: IncomingMessage) -> bool:
    """
    Check whether a message declares a PDF document.

    Actual file content must be validated after downloading.
    """

    if message.message_type != MessageType.DOCUMENT:
        return False

    if not message.media_id:
        return False

    mime_type = (message.mime_type or "").lower()

    return mime_type == "application/pdf"

# ============================================================
# 11. VALIDATE IMAGE METADATA
# ============================================================

def is_supported_image(message: IncomingMessage) -> bool:
    """
    Check whether an image declares a supported MIME type.
    """

    if message.message_type != MessageType.IMAGE:
        return False

    if not message.media_id:
        return False

    supported_mime_types = {
        "image/jpeg",
        "image/png",
    }

    mime_type = (message.mime_type or "").lower()

    return mime_type in supported_mime_types

# ============================================================
# 12. ROUTE AN INDIVIDUAL MESSAGE
# ============================================================

def route_message(message: IncomingMessage) -> RoutingResult:
    """
    Determine the next processing destination.

    Routing does not execute the destination.
    """

    # UNAUTHORIZED -> BLOCK BEFORE ANY FINANCIAL ROUTING

    if not is_authorized(message.sender):
        logger.warning(
            "Unauthorized WhatsApp access attempt from: %s",
            message.sender,
        )
        return RoutingResult(
            message=message,
            route=MessageRoute.UNAUTHORIZED,
            response=UNAUTHORIZED_RESPONSE,
        )

    # TEXT -> COMMAND PROCESSING

    if message.message_type == MessageType.TEXT:

        return RoutingResult(
            message=message,
            route=MessageRoute.COMMAND,
        )

    # DOCUMENT -> PDF PROCESSING

    if message.message_type == MessageType.DOCUMENT:

        if not message.media_id:

            return RoutingResult(
                message=message,
                route=MessageRoute.FALLBACK,
                response=INVALID_MEDIA_RESPONSE,
            )

        if is_pdf_document(message):

            return RoutingResult(
                message=message,
                route=MessageRoute.PDF,
            )

        return RoutingResult(
            message=message,
            route=MessageRoute.FALLBACK,
            response=UNSUPPORTED_DOCUMENT_RESPONSE,
        )

    # IMAGE -> OCR PROCESSING

    if message.message_type == MessageType.IMAGE:

        if is_supported_image(message):

            return RoutingResult(
                message=message,
                route=MessageRoute.OCR,
            )

        return RoutingResult(
            message=message,
            route=MessageRoute.FALLBACK,
            response=INVALID_MEDIA_RESPONSE,
        )

    # UNSUPPORTED MESSAGE -> FRENCH FALLBACK

    return RoutingResult(
        message=message,
        route=MessageRoute.FALLBACK,
        response=UNSUPPORTED_MESSAGE_RESPONSE,
    )

# ============================================================
# 13. PROCESS COMPLETE WEBHOOK PAYLOAD
# ============================================================

def process_messages(payload: dict) -> list[RoutingResult]:
    """
    Extract and classify all incoming WhatsApp messages.

    This function will be called by the authenticated webhook.

    No database changes, network requests or financial
    operations are performed here.
    """

    messages = extract_messages(payload)

    results = [
        route_message(message)
        for message in messages
    ]

    logger.info(
        "WhatsApp payload processed: %d message(s).",
        len(results),
    )

    return results