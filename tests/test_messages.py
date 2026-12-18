"""
MALEKESA AGENT
File: tests/test_messages.py

Automated tests for incoming WhatsApp message processing.
"""

import os
os.environ["AUTHORIZED_WHATSAPP_PHONES"] = "243999123456"

import pytest

from app.whatsapp.messages import (
    IncomingMessage,
    MessageType,
    MessageRoute,
    identify_message_type,
    parse_message,
    extract_messages,
    is_pdf_document,
    is_supported_image,
    route_message,
    process_messages,
    UNSUPPORTED_MESSAGE_RESPONSE,
    UNSUPPORTED_DOCUMENT_RESPONSE,
    INVALID_MEDIA_RESPONSE,
)

# ============================================================
# 0. TEST SENDER AUTHORIZATION - MUST BE AT TOP
# ============================================================

@pytest.fixture(autouse=True)
def authorize_sample_sender(monkeypatch):
    from app.whatsapp import messages

    # Patch env + every possible variable name messages.py might use
    monkeypatch.setenv("AUTHORIZED_WHATSAPP_PHONES", "243999123456")
    monkeypatch.setattr(messages, "AUTHORIZED_PHONES", {"243999123456"})
    if hasattr(messages, "AUTHORIZED_WHATSAPP_PHONES"):
        monkeypatch.setattr(messages, "AUTHORIZED_WHATSAPP_PHONES", {"243999123456"})
    if hasattr(messages, "AUTHORIZED_SENDERS"):
        monkeypatch.setattr(messages, "AUTHORIZED_SENDERS", {"243999123456"})

# ============================================================
# 1. TEST DATA HELPERS
# ============================================================

def make_text_message():
    return {
        "from": "243999123456",
        "id": "wamid.TEXT001",
        "timestamp": "1797500000",
        "type": "text",
        "text": {
            "body": "Bonjour Malekesa"
        },
    }

def make_document_message():
    return {
        "from": "243999123456",
        "id": "wamid.DOC001",
        "timestamp": "1797500000",
        "type": "document",
        "document": {
            "id": "MEDIA_PDF_001",
            "mime_type": "application/pdf",
            "filename": "rapport_journalier.pdf",
            "caption": "Rapport journalier",
            "sha256": "example_hash",
        },
    }

def make_image_message():
    return {
        "from": "243999123456",
        "id": "wamid.IMG001",
        "timestamp": "1797500000",
        "type": "image",
        "image": {
            "id": "MEDIA_IMG_001",
            "mime_type": "image/jpeg",
            "caption": "Fiche financière",
            "sha256": "example_image_hash",
        },
    }

def make_payload(messages):
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "BUSINESS_001",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "243999000000",
                                "phone_number_id": "PHONE_001",
                            },
                            "messages": messages,
                        },
                    }
                ],
            }
        ],
    }

# ============================================================
# 2. MESSAGE TYPE TESTS
# ============================================================

@pytest.mark.parametrize(
    "raw_type, expected",
    [
        ("text", MessageType.TEXT),
        ("document", MessageType.DOCUMENT),
        ("image", MessageType.IMAGE),
        ("audio", MessageType.UNSUPPORTED),
        ("video", MessageType.UNSUPPORTED),
        ("sticker", MessageType.UNSUPPORTED),
        (None, MessageType.UNSUPPORTED),
    ],
)
def test_identify_message_type(raw_type, expected):
    assert identify_message_type(raw_type) == expected

# ============================================================
# 3. TEXT MESSAGE TESTS
# ============================================================

def test_parse_text_message():
    message = parse_message(make_text_message())

    assert isinstance(message, IncomingMessage)
    assert message.sender == "243999123456"
    assert message.message_id == "wamid.TEXT001"
    assert message.message_type == MessageType.TEXT
    assert message.text == "Bonjour Malekesa"
    assert message.timestamp == "1797500000"

def test_text_whitespace_removed():
    raw = make_text_message()
    raw["text"]["body"] = "   Bonjour   "
    message = parse_message(raw)
    assert message.text == "Bonjour"

def test_empty_text_message_rejected():
    raw = make_text_message()
    raw["text"]["body"] = "   "
    assert parse_message(raw) is None

def test_missing_text_body_rejected():
    raw = make_text_message()
    raw["text"] = {}
    assert parse_message(raw) is None

# ============================================================
# 4. DOCUMENT MESSAGE TESTS
# ============================================================

def test_parse_document_message():
    message = parse_message(make_document_message())
    assert message.message_type == MessageType.DOCUMENT
    assert message.media_id == "MEDIA_PDF_001"
    assert message.mime_type == "application/pdf"
    assert message.filename == "rapport_journalier.pdf"
    assert message.caption == "Rapport journalier"
    assert message.sha256 == "example_hash"

def test_valid_pdf_document():
    message = parse_message(make_document_message())
    assert is_pdf_document(message) is True

def test_non_pdf_document():
    raw = make_document_message()
    raw["document"]["mime_type"] = "application/zip"
    message = parse_message(raw)
    assert is_pdf_document(message) is False

def test_pdf_without_media_id():
    raw = make_document_message()
    del raw["document"]["id"]
    message = parse_message(raw)
    assert is_pdf_document(message) is False

def test_pdf_extension_does_not_override_mime_type():
    raw = make_document_message()
    raw["document"]["filename"] = "fake.pdf"
    raw["document"]["mime_type"] = "application/zip"
    message = parse_message(raw)
    assert is_pdf_document(message) is False

# ============================================================
# 5. IMAGE MESSAGE TESTS
# ============================================================

def test_parse_image_message():
    message = parse_message(make_image_message())
    assert message.message_type == MessageType.IMAGE
    assert message.media_id == "MEDIA_IMG_001"
    assert message.mime_type == "image/jpeg"
    assert message.caption == "Fiche financière"

@pytest.mark.parametrize(
    "mime_type",
    [
        "image/jpeg",
        "image/png",
    ],
)
def test_supported_image(mime_type):
    raw = make_image_message()
    raw["image"]["mime_type"] = mime_type
    message = parse_message(raw)
    assert is_supported_image(message) is True

def test_unsupported_image():
    raw = make_image_message()
    raw["image"]["mime_type"] = "image/gif"
    message = parse_message(raw)
    assert is_supported_image(message) is False

def test_image_without_media_id():
    raw = make_image_message()
    del raw["image"]["id"]
    message = parse_message(raw)
    assert is_supported_image(message) is False

# ============================================================
# 6. INVALID MESSAGE TESTS
# ============================================================

@pytest.mark.parametrize(
    "field",
    [
        "from",
        "id",
        "type",
    ],
)
def test_missing_required_field(field):
    raw = make_text_message()
    del raw[field]
    assert parse_message(raw) is None

def test_invalid_sender():
    raw = make_text_message()
    raw["from"] = "invalid_sender"
    assert parse_message(raw) is None

def test_invalid_message_structure():
    assert parse_message(None) is None
    assert parse_message([]) is None
    assert parse_message("invalid") is None

# ============================================================
# 7. UNSUPPORTED MESSAGE TESTS
# ============================================================

def test_parse_unsupported_message():
    raw = {
        "from": "243999123456",
        "id": "wamid.AUDIO001",
        "type": "audio",
        "audio": {
            "id": "AUDIO001",
        },
    }
    message = parse_message(raw)
    assert message.message_type == MessageType.UNSUPPORTED
    assert message.original_type == "audio"

# ============================================================
# 8. WEBHOOK PAYLOAD EXTRACTION TESTS
# ============================================================

def test_extract_single_message():
    payload = make_payload([make_text_message()])
    messages = extract_messages(payload)
    assert len(messages) == 1
    assert messages[0].text == "Bonjour Malekesa"
    assert messages[0].phone_number_id == "PHONE_001"

def test_extract_multiple_messages():
    payload = make_payload([
        make_text_message(),
        make_document_message(),
        make_image_message(),
    ])
    messages = extract_messages(payload)
    assert len(messages) == 3
    assert messages[0].message_type == MessageType.TEXT
    assert messages[1].message_type == MessageType.DOCUMENT
    assert messages[2].message_type == MessageType.IMAGE

def test_extract_multiple_entries_and_changes():
    payload = make_payload([make_text_message()])
    document_payload = make_payload([make_document_message()])
    image_payload = make_payload([make_image_message()])
    payload["entry"].extend(document_payload["entry"])
    payload["entry"][0]["changes"].extend(image_payload["entry"][0]["changes"])
    messages = extract_messages(payload)
    assert len(messages) == 3

def test_empty_payload():
    assert extract_messages({}) == []

def test_invalid_payload_type():
    assert extract_messages(None) == []
    assert extract_messages([]) == []

def test_unsupported_webhook_object():
    payload = make_payload([make_text_message()])
    payload["object"] = "unknown_object"
    assert extract_messages(payload) == []

def test_delivery_status_event_ignored():
    payload = make_payload([])
    value = payload["entry"][0]["changes"][0]["value"]
    del value["messages"]
    value["statuses"] = [
        {
            "id": "wamid.STATUS001",
            "status": "delivered",
        }
    ]
    assert extract_messages(payload) == []

def test_invalid_message_does_not_stop_batch():
    payload = make_payload([
        None,
        {"type": "text"},
        make_text_message(),
    ])
    messages = extract_messages(payload)
    assert len(messages) == 1
    assert messages[0].message_type == MessageType.TEXT

# ============================================================
# 9. MESSAGE ROUTING TESTS
# ============================================================

def test_route_text_to_command():
    message = parse_message(make_text_message())
    result = route_message(message)
    assert result.route == MessageRoute.COMMAND
    assert result.response is None

def test_route_pdf_to_pdf_processing():
    message = parse_message(make_document_message())
    result = route_message(message)
    assert result.route == MessageRoute.PDF
    assert result.response is None

def test_route_image_to_ocr():
    message = parse_message(make_image_message())
    result = route_message(message)
    assert result.route == MessageRoute.OCR
    assert result.response is None

def test_route_unsupported_message_to_fallback():
    raw = {
        "from": "243999123456",
        "id": "wamid.VIDEO001",
        "type": "video",
    }
    message = parse_message(raw)
    result = route_message(message)
    assert result.route == MessageRoute.FALLBACK
    assert result.response == UNSUPPORTED_MESSAGE_RESPONSE

def test_route_non_pdf_document_to_fallback():
    raw = make_document_message()
    raw["document"]["mime_type"] = "application/zip"
    message = parse_message(raw)
    result = route_message(message)
    assert result.route == MessageRoute.FALLBACK
    assert result.response == UNSUPPORTED_DOCUMENT_RESPONSE

def test_route_missing_media_to_fallback():
    raw = make_document_message()
    del raw["document"]["id"]
    message = parse_message(raw)
    result = route_message(message)
    assert result.route == MessageRoute.FALLBACK
    assert result.response == INVALID_MEDIA_RESPONSE

# ============================================================
# 10. COMPLETE MESSAGE PROCESSING TEST
# ============================================================

def test_complete_message_processing():
    payload = make_payload([
        make_text_message(),
        make_document_message(),
        make_image_message(),
        {
            "from": "243999123456",
            "id": "wamid.OTHER001",
            "type": "sticker",
        },
    ])
    results = process_messages(payload)
    assert len(results) == 4
    assert results[0].route == MessageRoute.COMMAND
    assert results[1].route == MessageRoute.PDF
    assert results[2].route == MessageRoute.OCR
    assert results[3].route == MessageRoute.FALLBACK

# ============================================================
# 11. UNAUTHORIZED SENDER SECURITY TEST
# ============================================================

def test_unknown_sender_is_rejected():
    raw = make_text_message()
    raw["from"] = "243000000000"
    assert route_message(parse_message(raw)).route == MessageRoute.UNAUTHORIZED