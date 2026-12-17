"""

MALEKESA AGENT


Module:
    WhatsApp Cloud API Client

File:
    app/whatsapp/client.py

Description:
    Handles communication between MALEKESA AGENT and
    Meta WhatsApp Cloud API.

Responsibilities:
    1. Authenticate with WhatsApp Cloud API.
    2. Send WhatsApp text messages.
    3. Upload PDF documents.
    4. Send PDF documents through WhatsApp.
    5. Send approved WhatsApp message templates.
    6. Handle API errors and HTTP exceptions.

Architecture:
    Python + WhatsApp Cloud API

Financial System:
    Rice Mill Financial Management System
    Malekesa, Democratic Republic of Congo

"""

import os
import re
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

# Load .env from project root (2 folders up from this file)
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

# ==========================================================
# CONFIGURATION
# ==========================================================

GRAPH_API_VERSION = os.getenv(
    "WHATSAPP_API_VERSION",
    "v27.0"
)

GRAPH_API_BASE_URL = (
    f"https://graph.facebook.com/{GRAPH_API_VERSION}"
)

DEFAULT_TIMEOUT = 30

# ==========================================================
# CUSTOM EXCEPTION
# ==========================================================

class WhatsAppAPIError(Exception):
    """
    Raised when WhatsApp Cloud API returns an error.
    """

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        error_code: int | None = None,
        details: dict | None = None,
    ):

        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}

        super().__init__(message)

# ==========================================================
# WHATSAPP CLIENT
# ==========================================================

class WhatsAppClient:
    """
    Main client for WhatsApp Cloud API communication.
    """

    def __init__(self):

        self.access_token = os.getenv(
            "WHATSAPP_ACCESS_TOKEN"
        ) or os.getenv("WHATSAPP_TOKEN")

        self.phone_number_id = os.getenv(
            "WHATSAPP_PHONE_NUMBER_ID"
        )

        if not self.access_token:
            raise ValueError(
                "Missing WHATSAPP_ACCESS_TOKEN "
                "environment variable."
            )

        if not self.phone_number_id:
            raise ValueError(
                "Missing WHATSAPP_PHONE_NUMBER_ID "
                "environment variable."
            )

        if not re.fullmatch(
            r"\d+",
            self.phone_number_id
        ):
            raise ValueError(
                "WHATSAPP_PHONE_NUMBER_ID must contain digits only."
            )

        self.messages_url = (
            f"{GRAPH_API_BASE_URL}/"
            f"{self.phone_number_id}/messages"
        )

        self.media_url = (
            f"{GRAPH_API_BASE_URL}/"
            f"{self.phone_number_id}/media"
        )

        self.session = requests.Session()

        self.session.headers.update({
            "Authorization": f"Bearer {self.access_token}"
        })

    # ======================================================
    # PHONE NUMBER VALIDATION
    # ======================================================

    @staticmethod
    def _validate_phone_number(phone_number: str) -> str:
        """
        Normalize a WhatsApp recipient phone number.

        Accepts international numbers with optional spaces,
        plus signs, parentheses and hyphens.

        Returns digits only.
        """

        if not isinstance(phone_number, str):
            raise ValueError(
                "Phone number must be a string."
            )

        normalized = re.sub(
            r"[\s()+-]",
            "",
            phone_number
        )

        if not normalized.isdigit():
            raise ValueError(
                "Invalid WhatsApp phone number."
            )

        if not 8 <= len(normalized) <= 15:
            raise ValueError(
                "Phone number must contain between "
                "8 and 15 digits."
            )

        return normalized

    # ======================================================
    # HTTP REQUEST HANDLER
    # ======================================================

    def _request(
        self,
        method: str,
        url: str,
        **kwargs: Any
    ) -> dict:

        """
        Execute an HTTP request against Meta Graph API.

        Handles:
            - HTTP errors
            - API errors
            - Connection errors
            - Request timeouts
            - Invalid JSON responses
        """

        kwargs.setdefault(
            "timeout",
            DEFAULT_TIMEOUT
        )

        try:

            response = self.session.request(
                method=method,
                url=url,
                **kwargs
            )

        except requests.Timeout as exc:

            raise WhatsAppAPIError(
                "WhatsApp API request timed out."
            ) from exc

        except requests.ConnectionError as exc:

            raise WhatsAppAPIError(
                "Could not connect to WhatsApp API."
            ) from exc

        except requests.RequestException as exc:

            raise WhatsAppAPIError(
                "WhatsApp API request failed."
            ) from exc

        try:

            result = response.json()

        except ValueError as exc:

            raise WhatsAppAPIError(
                "WhatsApp API returned an invalid response.",
                status_code=response.status_code
            ) from exc

        if not response.ok:

            error = result.get("error", {})

            error_message = error.get(
                "message",
                "Unknown WhatsApp API error."
            )

            raise WhatsAppAPIError(
                message=error_message,
                status_code=response.status_code,
                error_code=error.get("code"),
                details=error
            )

        return result

    # ======================================================
    # SEND TEXT MESSAGE
    # ======================================================

    def send_text_message(
        self,
        recipient: str,
        message: str
    ) -> dict:

        """
        Send a WhatsApp text message.

        Parameters:
            recipient:
                International recipient phone number.

            message:
                Text message to send.

        Returns:
            WhatsApp API response.
        """

        recipient = self._validate_phone_number(
            recipient
        )

        if not isinstance(message, str) or not message.strip():
            raise ValueError(
                "Message cannot be empty."
            )

        if len(message) > 4096:
            raise ValueError(
                "WhatsApp text messages cannot exceed "
                "4096 characters."
            )

        payload = {

            "messaging_product": "whatsapp",

            "recipient_type": "individual",

            "to": recipient,

            "type": "text",

            "text": {
                "preview_url": False,
                "body": message
            }

        }

        return self._request(
            "POST",
            self.messages_url,
            json=payload
        )

    # ======================================================
    # UPLOAD PDF DOCUMENT
    # ======================================================

    def upload_document(
        self,
        file_path: str | Path
    ) -> str:

        """
        Upload a PDF document to WhatsApp Cloud API.

        Returns:
            WhatsApp media ID.

        The media ID can subsequently be used
        to send the document.
        """

        file_path = Path(file_path)

        if not file_path.exists():
            raise FileNotFoundError(
                f"Document not found: {file_path}"
            )

        if not file_path.is_file():
            raise ValueError(
                "The provided path is not a file."
            )

        if file_path.suffix.lower() != ".pdf":
            raise ValueError(
                "Only PDF documents are supported."
            )

        if file_path.stat().st_size == 0:
            raise ValueError(
                "Cannot upload an empty PDF."
            )

        payload = {

            "messaging_product": "whatsapp"

        }

        try:

            with file_path.open("rb") as document:

                files = {

                    "file": (
                        file_path.name,
                        document,
                        "application/pdf"
                    )

                }

                response = self._request(
                    "POST",
                    self.media_url,
                    data=payload,
                    files=files
                )

        except OSError as exc:

            raise WhatsAppAPIError(
                "Could not read the PDF document."
            ) from exc

        media_id = response.get("id")

        if not media_id:
            raise WhatsAppAPIError(
                "WhatsApp did not return a media ID."
            )

        return media_id

    # ======================================================
    # SEND PDF DOCUMENT
    # ======================================================

    def send_document(
        self,
        recipient: str,
        file_path: str | Path,
        caption: str = ""
    ) -> dict:

        """
        Upload and send a PDF document through WhatsApp.

        Parameters:
            recipient:
                Recipient phone number.

            file_path:
                Local PDF file path.

            caption:
                Optional document description.

        Returns:
            WhatsApp API response.
        """

        recipient = self._validate_phone_number(
            recipient
        )

        file_path = Path(file_path)

        media_id = self.upload_document(
            file_path
        )

        payload = {

            "messaging_product": "whatsapp",

            "recipient_type": "individual",

            "to": recipient,

            "type": "document",

            "document": {

                "id": media_id,

                "filename": file_path.name

            }

        }

        if caption:
            payload["document"]["caption"] = caption

        return self._request(
            "POST",
            self.messages_url,
            json=payload
        )

    # ======================================================
    # SEND APPROVED MESSAGE TEMPLATE
    # ======================================================

    def send_template_message(
        self,
        recipient: str,
        template_name: str,
        language: str = "en",
        components: list | None = None
    ) -> dict:

        """
        Send an approved WhatsApp message template.

        Useful for:
            - Weekly financial reports.
            - Monthly financial reports.
            - Automated notifications.
            - Messages outside the 24-hour service window.

        The template must already be approved by Meta.
        """

        recipient = self._validate_phone_number(
            recipient
        )

        if not template_name:
            raise ValueError(
                "Template name cannot be empty."
            )

        payload = {

            "messaging_product": "whatsapp",

            "recipient_type": "individual",

            "to": recipient,

            "type": "template",

            "template": {

                "name": template_name,

                "language": {
                    "code": language
                }

            }

        }

        if components:
            payload["template"]["components"] = components

        return self._request(
            "POST",
            self.messages_url,
            json=payload
        )

    # ======================================================
    # CLOSE CLIENT SESSION
    # ======================================================

    def close(self) -> None:

        """
        Close the HTTP session.
        """

        self.session.close()

    # ======================================================
    # CONTEXT MANAGER
    # ======================================================

    def __enter__(self):

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback
    ):

        self.close()

        return False

# ==========================================================
# MODULE INFORMATION
# ==========================================================

if __name__ == "__main__":

    print("=" * 55)

    print("MALEKESA AGENT - WHATSAPP CLIENT")

    print("=" * 55)

    try:

        client = WhatsAppClient()

        print("WhatsApp client initialized successfully.")

        print("Graph API:", GRAPH_API_VERSION)

        print("Phone Number ID:", client.phone_number_id)

        print("Authentication: CONFIGURED")

        client.close()

    except ValueError as error:

        print("Configuration error:", error)

    print("=" * 55)