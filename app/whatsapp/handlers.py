"""
============================================================
MALEKESA AGENT
============================================================

Module:
    WhatsApp Message Handlers

File:
    app/whatsapp/handlers.py

Responsibilities:
    1. Authorize incoming WhatsApp senders.
    2. Prevent duplicate message processing.
    3. Recognize French commands.
    4. Handle PDF documents.
    5. Handle supported images.
    6. Handle unsupported messages.
    7. Return structured processing results.

Security:
    - Fail-closed owner authorization.
    - Persistent SQLite duplicate protection.
    - No unauthorized financial operations.
    - No automatic financial data modification.

============================================================
"""

import os
import re
import sqlite3
import logging
import unicodedata

from pathlib import Path
from dataclasses import dataclass
from contextlib import closing


logger = logging.getLogger(__name__)


# ==========================================================
# CONFIGURATION
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DB_PATH = (
    PROJECT_ROOT / "data" / "whatsapp_messages.db"
)

SUPPORTED_COMMANDS = {
    "BONJOUR",
    "AIDE",
    "SOLDE",
    "SEMAINE",
    "MOIS",
    "RAPPORT",
    "STATUT",
    "CONFIRMER",
    "ANNULER",
}

SUPPORTED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
}


# ==========================================================
# HANDLER RESULT
# ==========================================================

@dataclass(frozen=True)
class HandlerResult:
    success: bool
    status: str
    response: str
    action: str | None = None


# ==========================================================
# PHONE NUMBER NORMALIZATION
# ==========================================================

def normalize_phone_number(phone: str) -> str:
    """
    Normalize an international phone number.

    Accepts digits, spaces, hyphens and a leading plus sign.
    Returns an empty string for invalid numbers.
    """

    if not isinstance(phone, str):
        return ""

    phone = phone.strip()

    if not re.fullmatch(r"\+?[0-9 -]+", phone):
        return ""

    phone = re.sub(r"[ +\-]", "", phone)

    if not re.fullmatch(r"[1-9][0-9]{7,14}", phone):
        return ""

    return phone


# ==========================================================
# OWNER AUTHORIZATION
# ==========================================================

def authorize_sender(
    sender: str,
    owner_phone: str | None = None,
) -> bool:
    """
    Verify that the sender is the authorized owner.

    Authorization fails when the owner number is missing
    or invalid.
    """

    if owner_phone is None:
        owner_phone = os.getenv(
            "WHATSAPP_OWNER_PHONE", ""
        )

    normalized_sender = normalize_phone_number(sender)

    normalized_owner = normalize_phone_number(
        owner_phone
    )

    if not normalized_sender or not normalized_owner:
        return False

    return normalized_sender == normalized_owner


# ==========================================================
# DUPLICATE PROTECTION DATABASE
# ==========================================================

def initialize_message_store(
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    """
    Initialize the persistent WhatsApp message store.
    """

    db_path = Path(db_path)

    db_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with closing(
        sqlite3.connect(db_path, timeout=10)
    ) as connection:

        connection.execute("PRAGMA journal_mode=WAL")

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS processed_messages (
                message_id TEXT PRIMARY KEY NOT NULL,
                sender TEXT NOT NULL,
                processed_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.commit()


def is_duplicate_message(
    message_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> bool:
    """
    Check whether a message ID already exists.
    """

    initialize_message_store(db_path)

    with closing(
        sqlite3.connect(db_path, timeout=10)
    ) as connection:

        result = connection.execute(
            """
            SELECT 1
            FROM processed_messages
            WHERE message_id = ?
            """,
            (message_id,),
        ).fetchone()

        return result is not None


def register_message(
    message_id: str,
    sender: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> bool:
    """
    Atomically register a message ID.

    Returns:
        True: new message.
        False: duplicate message.
    """

    if not isinstance(message_id, str):
        raise ValueError("Invalid message ID")

    if not message_id.strip():
        raise ValueError("Message ID cannot be empty")

    sender = normalize_phone_number(sender)

    if not sender:
        raise ValueError("Invalid sender")

    initialize_message_store(db_path)

    with closing(
        sqlite3.connect(db_path, timeout=10)
    ) as connection:

        cursor = connection.execute(
            """
            INSERT INTO processed_messages (
                message_id,
                sender
            )
            VALUES (?, ?)
            ON CONFLICT(message_id) DO NOTHING
            """,
            (message_id, sender),
        )

        connection.commit()

        return cursor.rowcount == 1


# ==========================================================
# COMMAND NORMALIZATION
# ==========================================================

def normalize_command(text: str) -> str:
    """
    Normalize French commands.

    Examples:
        " aide " -> "AIDE"
        "statût" -> "STATUT"
        "Bonjour" -> "BONJOUR"
    """

    if not isinstance(text, str):
        return ""

    text = unicodedata.normalize("NFKD", text)

    text = "".join(
        character
        for character in text
        if not unicodedata.combining(character)
    )

    return text.strip().upper()


# ==========================================================
# HELP MESSAGE
# ==========================================================

def get_help_message() -> str:

    return (
        "MALEKESA AGENT\n"
        "Assistant de gestion financière\n\n"
        "Commandes disponibles :\n\n"
        "BONJOUR - Accueil\n"
        "AIDE - Liste des commandes\n"
        "SOLDE - Solde actuel\n"
        "SEMAINE / Report this week - Rapport hebdomadaire\n"
        "MOIS - Rapport mensuel\n"
        "RAPPORT - Rapport financier PDF\n"
        "STATUT - Situation financière\n"
        "CONFIRMER - Confirmer les données\n"
        "ANNULER - Annuler une validation\n\n"
        "Vous pouvez également envoyer une fiche "
        "financière au format PDF ou image."
    )


# ==========================================================
# COMMAND HANDLER
# ==========================================================

def handle_command(text: str) -> HandlerResult:

    command = normalize_command(text)

    if command not in SUPPORTED_COMMANDS:

        return HandlerResult(
            success=False,
            status="UNKNOWN_COMMAND",
            response=(
                "Commande inconnue. "
                "Envoyez AIDE pour consulter "
                "les commandes disponibles."
            ),
        )

    if command == "BONJOUR":

        return HandlerResult(
            success=True,
            status="SUCCESS",
            response=(
                "Bonjour ! Bienvenue dans MALEKESA AGENT.\n\n"
                "Votre assistant de gestion financière "
                "de la rizerie.\n\n"
                "Envoyez AIDE pour commencer."
            ),
            action="WELCOME",
        )

    if command == "AIDE":

        return HandlerResult(
            success=True,
            status="SUCCESS",
            response=get_help_message(),
            action="HELP",
        )

    actions = {
        "SOLDE": "GET_BALANCE",
        "SEMAINE": "WEEKLY_REPORT",
        "MOIS": "MONTHLY_REPORT",
        "RAPPORT": "GENERATE_PDF",
        "STATUT": "FINANCIAL_STATUS",
        "CONFIRMER": "CONFIRM_DATA",
        "ANNULER": "CANCEL_VALIDATION",
    }

    return HandlerResult(
        success=True,
        status="PENDING_IMPLEMENTATION",
        response=(
            "Commande reconnue. "
            "Cette fonctionnalité sera disponible "
            "après son activation."
        ),
        action=actions[command],
    )


# ==========================================================
# PDF DOCUMENT HANDLER
# ==========================================================

def handle_document(
    media_id: str,
    mime_type: str,
    filename: str | None = None,
) -> HandlerResult:

    if not isinstance(media_id, str) or not media_id.strip():

        return HandlerResult(
            success=False,
            status="MISSING_MEDIA_ID",
            response="Document invalide.",
        )

    if mime_type != "application/pdf":

        return HandlerResult(
            success=False,
            status="UNSUPPORTED_DOCUMENT",
            response=(
                "Format non pris en charge. "
                "Veuillez envoyer un document PDF."
            ),
        )

    return HandlerResult(
        success=True,
        status="PDF_PENDING",
        response=(
            "Document PDF identifié. "
            "Le téléchargement et l'analyse "
            "ne sont pas encore activés."
        ),
        action="PROCESS_PDF",
    )


# ==========================================================
# IMAGE HANDLER
# ==========================================================

def handle_image(
    media_id: str,
    mime_type: str,
) -> HandlerResult:

    if not isinstance(media_id, str) or not media_id.strip():

        return HandlerResult(
            success=False,
            status="MISSING_MEDIA_ID",
            response="Image invalide.",
        )

    if mime_type not in SUPPORTED_IMAGE_TYPES:

        return HandlerResult(
            success=False,
            status="UNSUPPORTED_IMAGE",
            response=(
                "Format d'image non pris en charge. "
                "Veuillez envoyer une image JPEG ou PNG."
            ),
        )

    return HandlerResult(
        success=True,
        status="OCR_PENDING",
        response=(
            "Image identifiée. "
            "L'extraction automatique des données "
            "n'est pas encore activée."
        ),
        action="PROCESS_OCR",
    )


# ==========================================================
# UNSUPPORTED MESSAGE HANDLER
# ==========================================================

def handle_unsupported() -> HandlerResult:

    return HandlerResult(
        success=False,
        status="UNSUPPORTED_MESSAGE",
        response=(
            "Ce type de message n'est pas pris en charge.\n\n"
            "Veuillez envoyer une commande, "
            "un document PDF ou une image JPEG/PNG."
        ),
    )


# ==========================================================
# MAIN MESSAGE HANDLER
# ==========================================================

def handle_message(
    sender: str,
    message_id: str,
    message_type: str,
    text: str = "",
    media_id: str = "",
    mime_type: str = "",
    filename: str | None = None,
    owner_phone: str | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> HandlerResult:
    """
    Main entry point for incoming WhatsApp messages.

    Processing order:
        1. Authorize sender.
        2. Validate message ID.
        3. Atomically register message.
        4. Route message to the appropriate handler.

    This module does not send WhatsApp messages or
    modify financial records.
    """

    # STEP 1: Owner authorization

    if not authorize_sender(sender, owner_phone):

        logger.warning(
            "Unauthorized WhatsApp sender rejected."
        )

        return HandlerResult(
            success=False,
            status="UNAUTHORIZED",
            response="",
        )

    # STEP 2: Message validation

    if (
        not isinstance(message_id, str)
        or not message_id.strip()
    ):

        return HandlerResult(
            success=False,
            status="INVALID_MESSAGE_ID",
            response="Identifiant du message invalide.",
        )

    # STEP 3: Persistent duplicate protection

    if not register_message(
        message_id,
        sender,
        db_path,
    ):

        logger.info("Duplicate WhatsApp message ignored.")

        return HandlerResult(
            success=False,
            status="DUPLICATE",
            response="",
        )

    # STEP 4: Message routing

    if message_type == "text":

        return handle_command(text)

    if message_type == "document":

        return handle_document(
            media_id,
            mime_type,
            filename,
        )

    if message_type == "image":

        return handle_image(
            media_id,
            mime_type,
        )

    return handle_unsupported()