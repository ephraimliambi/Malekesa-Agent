"""
============================================================
MALEKESA AGENT
============================================================

Test Module:
    WhatsApp Message Handlers

File:
    tests/test_handlers.py

============================================================
"""

import sqlite3
import pytest

from concurrent.futures import ThreadPoolExecutor

from app.whatsapp.handlers import (
    HandlerResult,
    normalize_phone_number,
    authorize_sender,
    initialize_message_store,
    is_duplicate_message,
    register_message,
    normalize_command,
    get_help_message,
    handle_command,
    handle_document,
    handle_image,
    handle_unsupported,
    handle_message,
)


# ==========================================================
# TEST CONFIGURATION
# ==========================================================

OWNER = "243000000001"
UNKNOWN_USER = "243000000002"


@pytest.fixture
def message_db(tmp_path):

    return tmp_path / "test_messages.db"


# ==========================================================
# PHONE NUMBER TESTS
# ==========================================================

@pytest.mark.parametrize(
    "phone, expected",
    [
        ("243000000001", OWNER),
        ("+243000000001", OWNER),
        ("+243 000 000 001", OWNER),
        ("243-000-000-001", OWNER),
        ("", ""),
        ("abc", ""),
        (None, ""),
        ("123", ""),
        ("0243000000001", ""),
        ("243abc000000001", ""),
    ],
)
def test_normalize_phone_number(phone, expected):

    assert normalize_phone_number(phone) == expected


# ==========================================================
# AUTHORIZATION TESTS
# ==========================================================

def test_authorized_owner():

    assert authorize_sender(OWNER, OWNER)


def test_authorized_owner_with_plus():

    assert authorize_sender(
        "+" + OWNER,
        OWNER,
    )


def test_unauthorized_sender():

    assert not authorize_sender(
        UNKNOWN_USER,
        OWNER,
    )


def test_empty_sender():

    assert not authorize_sender("", OWNER)


def test_empty_owner():

    assert not authorize_sender(OWNER, "")


def test_invalid_owner():

    assert not authorize_sender(OWNER, "invalid")


def test_owner_from_environment(monkeypatch):

    monkeypatch.setenv(
        "WHATSAPP_OWNER_PHONE",
        OWNER,
    )

    assert authorize_sender(OWNER)


def test_missing_environment_owner(monkeypatch):

    monkeypatch.delenv(
        "WHATSAPP_OWNER_PHONE",
        raising=False,
    )

    assert not authorize_sender(OWNER)


# ==========================================================
# DATABASE TESTS
# ==========================================================

def test_initialize_message_store(message_db):

    initialize_message_store(message_db)

    assert message_db.exists()


def test_initialize_message_store_twice(message_db):

    initialize_message_store(message_db)

    initialize_message_store(message_db)

    assert message_db.exists()


def test_database_table_exists(message_db):

    initialize_message_store(message_db)

    connection = sqlite3.connect(message_db)

    try:

        result = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            AND name = 'processed_messages'
            """
        ).fetchone()

        assert result is not None

    finally:

        connection.close()


def test_new_message_not_duplicate(message_db):

    assert not is_duplicate_message(
        "wamid.001",
        message_db,
    )


def test_register_message(message_db):

    assert register_message(
        "wamid.001",
        OWNER,
        message_db,
    )


def test_duplicate_message_detected(message_db):

    register_message(
        "wamid.001",
        OWNER,
        message_db,
    )

    assert is_duplicate_message(
        "wamid.001",
        message_db,
    )


def test_duplicate_registration_rejected(message_db):

    assert register_message(
        "wamid.001",
        OWNER,
        message_db,
    )

    assert not register_message(
        "wamid.001",
        OWNER,
        message_db,
    )


def test_multiple_unique_messages(message_db):

    assert register_message(
        "wamid.001",
        OWNER,
        message_db,
    )

    assert register_message(
        "wamid.002",
        OWNER,
        message_db,
    )


def test_duplicate_protection_persists(message_db):

    register_message(
        "wamid.persistent",
        OWNER,
        message_db,
    )

    initialize_message_store(message_db)

    assert is_duplicate_message(
        "wamid.persistent",
        message_db,
    )


def test_empty_message_registration(message_db):

    with pytest.raises(ValueError):

        register_message(
            "",
            OWNER,
            message_db,
        )


def test_invalid_sender_registration(message_db):

    with pytest.raises(ValueError):

        register_message(
            "wamid.001",
            "",
            message_db,
        )


def test_concurrent_duplicate_registration(message_db):

    initialize_message_store(message_db)

    def register():

        return register_message(
            "wamid.concurrent",
            OWNER,
            message_db,
        )

    with ThreadPoolExecutor(max_workers=4) as executor:

        futures = [
            executor.submit(register)
            for _ in range(4)
        ]

        results = [
            future.result()
            for future in futures
        ]

    assert results.count(True) == 1

    assert results.count(False) == 3


# ==========================================================
# COMMAND NORMALIZATION TESTS
# ==========================================================

@pytest.mark.parametrize(
    "text, expected",
    [
        ("bonjour", "BONJOUR"),
        (" aide ", "AIDE"),
        ("Solde", "SOLDE"),
        ("statût", "STATUT"),
        ("CONFIRMER", "CONFIRMER"),
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_command(text, expected):

    assert normalize_command(text) == expected


# ==========================================================
# COMMAND HANDLER TESTS
# ==========================================================

def test_bonjour_command():

    result = handle_command("BONJOUR")

    assert result.success

    assert result.action == "WELCOME"

    assert "MALEKESA AGENT" in result.response


def test_aide_command():

    result = handle_command("AIDE")

    assert result.success

    assert result.action == "HELP"


def test_help_message_contains_commands():

    response = get_help_message()

    assert "SOLDE" in response

    assert "SEMAINE" in response

    assert "MOIS" in response

    assert "CONFIRMER" in response


@pytest.mark.parametrize(
    "command, expected_action",
    [
        ("SOLDE", "GET_BALANCE"),
        ("SEMAINE", "WEEKLY_REPORT"),
        ("MOIS", "MONTHLY_REPORT"),
        ("RAPPORT", "GENERATE_PDF"),
        ("STATUT", "FINANCIAL_STATUS"),
        ("CONFIRMER", "CONFIRM_DATA"),
        ("ANNULER", "CANCEL_VALIDATION"),
    ],
)
def test_financial_commands(command, expected_action):

    result = handle_command(command)

    assert result.success

    assert result.status == "PENDING_IMPLEMENTATION"

    assert result.action == expected_action


def test_unknown_command():

    result = handle_command("HELLO")

    assert not result.success

    assert result.status == "UNKNOWN_COMMAND"


def test_empty_command():

    result = handle_command("")

    assert not result.success


# ==========================================================
# PDF HANDLER TESTS
# ==========================================================

def test_valid_pdf_document():

    result = handle_document(
        media_id="123456",
        mime_type="application/pdf",
        filename="rapport.pdf",
    )

    assert result.success

    assert result.status == "PDF_PENDING"

    assert result.action == "PROCESS_PDF"


def test_pdf_without_media_id():

    result = handle_document(
        media_id="",
        mime_type="application/pdf",
    )

    assert not result.success

    assert result.status == "MISSING_MEDIA_ID"


def test_unsupported_document():

    result = handle_document(
        media_id="123456",
        mime_type="application/msword",
        filename="rapport.doc",
    )

    assert not result.success

    assert result.status == "UNSUPPORTED_DOCUMENT"


def test_pdf_extension_does_not_override_mime():

    result = handle_document(
        media_id="123456",
        mime_type="application/zip",
        filename="fake.pdf",
    )

    assert not result.success


# ==========================================================
# IMAGE HANDLER TESTS
# ==========================================================

@pytest.mark.parametrize(
    "mime_type",
    [
        "image/jpeg",
        "image/png",
    ],
)
def test_supported_image(mime_type):

    result = handle_image(
        media_id="123456",
        mime_type=mime_type,
    )

    assert result.success

    assert result.status == "OCR_PENDING"

    assert result.action == "PROCESS_OCR"


def test_unsupported_image():

    result = handle_image(
        media_id="123456",
        mime_type="image/gif",
    )

    assert not result.success

    assert result.status == "UNSUPPORTED_IMAGE"


def test_image_without_media_id():

    result = handle_image(
        media_id="",
        mime_type="image/jpeg",
    )

    assert not result.success

    assert result.status == "MISSING_MEDIA_ID"


# ==========================================================
# UNSUPPORTED MESSAGE TESTS
# ==========================================================

def test_unsupported_message():

    result = handle_unsupported()

    assert not result.success

    assert result.status == "UNSUPPORTED_MESSAGE"


# ==========================================================
# MAIN HANDLER INTEGRATION TESTS
# ==========================================================

def test_authorized_text_message(message_db):

    result = handle_message(
        sender=OWNER,
        message_id="wamid.001",
        message_type="text",
        text="BONJOUR",
        owner_phone=OWNER,
        db_path=message_db,
    )

    assert isinstance(result, HandlerResult)

    assert result.success

    assert result.action == "WELCOME"


def test_unauthorized_message(message_db):

    result = handle_message(
        sender=UNKNOWN_USER,
        message_id="wamid.002",
        message_type="text",
        text="SOLDE",
        owner_phone=OWNER,
        db_path=message_db,
    )

    assert not result.success

    assert result.status == "UNAUTHORIZED"

    assert result.response == ""


def test_unauthorized_message_not_registered(message_db):

    handle_message(
        sender=UNKNOWN_USER,
        message_id="wamid.003",
        message_type="text",
        text="SOLDE",
        owner_phone=OWNER,
        db_path=message_db,
    )

    assert not is_duplicate_message(
        "wamid.003",
        message_db,
    )


def test_duplicate_message_ignored(message_db):

    parameters = {
        "sender": OWNER,
        "message_id": "wamid.004",
        "message_type": "text",
        "text": "AIDE",
        "owner_phone": OWNER,
        "db_path": message_db,
    }

    first_result = handle_message(**parameters)

    second_result = handle_message(**parameters)

    assert first_result.success

    assert not second_result.success

    assert second_result.status == "DUPLICATE"

    assert second_result.response == ""


def test_invalid_message_id(message_db):

    result = handle_message(
        sender=OWNER,
        message_id="",
        message_type="text",
        text="AIDE",
        owner_phone=OWNER,
        db_path=message_db,
    )

    assert not result.success

    assert result.status == "INVALID_MESSAGE_ID"


def test_document_message_routing(message_db):

    result = handle_message(
        sender=OWNER,
        message_id="wamid.005",
        message_type="document",
        media_id="123456",
        mime_type="application/pdf",
        filename="rapport.pdf",
        owner_phone=OWNER,
        db_path=message_db,
    )

    assert result.success

    assert result.action == "PROCESS_PDF"


def test_image_message_routing(message_db):

    result = handle_message(
        sender=OWNER,
        message_id="wamid.006",
        message_type="image",
        media_id="123456",
        mime_type="image/png",
        owner_phone=OWNER,
        db_path=message_db,
    )

    assert result.success

    assert result.action == "PROCESS_OCR"


@pytest.mark.parametrize(
    "message_type",
    [
        "audio",
        "video",
        "sticker",
        "location",
        "contacts",
    ],
)
def test_unsupported_message_routing(
    message_db,
    message_type,
):

    result = handle_message(
        sender=OWNER,
        message_id=f"wamid.{message_type}",
        message_type=message_type,
        owner_phone=OWNER,
        db_path=message_db,
    )

    assert not result.success

    assert result.status == "UNSUPPORTED_MESSAGE"


def test_missing_owner_configuration(
    message_db,
    monkeypatch,
):

    monkeypatch.delenv(
        "WHATSAPP_OWNER_PHONE",
        raising=False,
    )

    result = handle_message(
        sender=OWNER,
        message_id="wamid.007",
        message_type="text",
        text="SOLDE",
        db_path=message_db,
    )

    assert not result.success

    assert result.status == "UNAUTHORIZED"