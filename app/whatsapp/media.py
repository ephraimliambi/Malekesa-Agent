"""
============================================================
MALEKESA AGENT
============================================================

Module:
    WhatsApp Media Download Manager

File:
    app/whatsapp/media.py

Responsibilities:
    1. Download WhatsApp financial documents.
    2. Support PDF, JPEG and PNG files.
    3. Verify authorized senders.
    4. Validate file sizes and formats.
    5. Verify SHA-256 integrity.
    6. Store downloaded files securely.
    7. Handle network and API errors.
    8. Remove incomplete downloads.

Project:
    Rice Mill Financial Management System
    Malekesa, Democratic Republic of Congo

============================================================
"""

import base64
import hashlib
import re

from pathlib import Path
from tempfile import NamedTemporaryFile

import requests

from .client import (
    DEFAULT_TIMEOUT,
    GRAPH_API_BASE_URL,
    WhatsAppAPIError,
    WhatsAppClient,
)

from .messages import (
    IncomingMessage,
    is_authorized,
    is_pdf_document,
    is_supported_image,
)


# ============================================================
# 1. CONFIGURATION
# ============================================================

DOWNLOAD_DIR = (
    Path(__file__).resolve().parents[2]
    / "private"
    / "downloads"
)

# Maximum download size: 10 MiB
MAX_BYTES = 10 * 1024 * 1024


# ============================================================
# 2. SUPPORTED FILE FORMATS
# ============================================================

FORMATS = {

    "application/pdf": (
        ".pdf",
        b"%PDF-"
    ),

    "image/jpeg": (
        ".jpg",
        b"\xff\xd8\xff"
    ),

    "image/png": (
        ".png",
        b"\x89PNG\r\n\x1a\n"
    ),

}


# ============================================================
# 3. CUSTOM EXCEPTION
# ============================================================

class MediaError(WhatsAppAPIError):
    """
    Raised when WhatsApp media downloading fails
    or a downloaded document fails validation.
    """


# ============================================================
# 4. HTTP RESPONSE VALIDATION
# ============================================================

class MediaTransferError(MediaError):
    """Transport or storage failure that can be retried."""


def _check_response(response):
    """
    Accept successful HTTP 200 responses only.

    Redirects and HTTP errors are rejected.
    """

    if response.status_code != 200:

        raise MediaError(
            "WhatsApp media request failed.",
            status_code=response.status_code
        )


# ============================================================
# 5. SHA-256 INTEGRITY VERIFICATION
# ============================================================

def _matches(value, digest):
    """
    Compare a calculated SHA-256 digest against
    hexadecimal or Base64 representations.
    """

    if not isinstance(value, str):
        return False

    return (

        value.lower() == digest.hexdigest()

        or

        value == base64.b64encode(
            digest.digest()
        ).decode("ascii")

    )


# ============================================================
# 6. DOWNLOAD WHATSAPP MEDIA
# ============================================================

def download_media(
    client: WhatsAppClient,
    message: IncomingMessage,
    *,
    directory: Path = DOWNLOAD_DIR,
) -> Path:

    """
    Download an authorized WhatsApp document or image.

    Parameters:
        client:
            Authenticated WhatsApp API client.

        message:
            Parsed incoming WhatsApp message.

        directory:
            Destination directory for downloaded files.

    Returns:
        Path to the successfully downloaded file.

    Raises:
        MediaError if downloading or validation fails.

    Important:
        Call this function after webhook signature
        verification.

        A file signature is only a format check.
        Treat downloaded contents as untrusted.
    """

    # --------------------------------------------------------
    # 6.1 VERIFY AUTHORIZED SENDER
    # --------------------------------------------------------

    if not is_authorized(message.sender):

        raise MediaError(
            "Unauthorized sender."
        )

    # --------------------------------------------------------
    # 6.2 VERIFY WHATSAPP BUSINESS ACCOUNT
    # --------------------------------------------------------

    if (
        message.phone_number_id
        and message.phone_number_id != client.phone_number_id
    ):

        raise MediaError(
            "Wrong WhatsApp account."
        )

    # --------------------------------------------------------
    # 6.3 VERIFY SUPPORTED MEDIA TYPE
    # --------------------------------------------------------

    if not (
        is_pdf_document(message)
        or is_supported_image(message)
    ):

        raise MediaError(
            "Unsupported media."
        )

    # --------------------------------------------------------
    # 6.4 VALIDATE MEDIA ID
    # --------------------------------------------------------

    if not re.fullmatch(
        r"[0-9]{1,64}",
        message.media_id
    ):

        raise MediaError(
            "Invalid media ID."
        )

    # --------------------------------------------------------
    # 6.5 PREPARE API ENDPOINT
    # --------------------------------------------------------

    mime = message.mime_type.lower()

    endpoint = (
        f"{GRAPH_API_BASE_URL}/"
        f"{message.media_id}"
    )

    try:

        # ----------------------------------------------------
        # 6.6 RETRIEVE MEDIA METADATA
        # ----------------------------------------------------

        with client.session.get(

            endpoint,

            params={
                "phone_number_id": client.phone_number_id
            },

            timeout=DEFAULT_TIMEOUT,

            allow_redirects=False,

        ) as response:

            _check_response(response)

            metadata = response.json()

        # ----------------------------------------------------
        # 6.7 VALIDATE MEDIA METADATA
        # ----------------------------------------------------

        if (
            not isinstance(metadata, dict)
            or metadata.get("id") != message.media_id
        ):

            raise MediaError(
                "Incorrect media metadata."
            )

        # ----------------------------------------------------
        # 6.8 VERIFY MIME TYPE
        # ----------------------------------------------------

        if metadata.get("mime_type") != mime:

            raise MediaError(
                "Media type mismatch."
            )

        # ----------------------------------------------------
        # 6.9 VERIFY FILE SIZE
        # ----------------------------------------------------

        size = metadata.get("file_size")

        if (
            type(size) is not int
            or not 0 < size <= MAX_BYTES
        ):

            raise MediaError(
                "Invalid media size."
            )

        # ----------------------------------------------------
        # 6.10 VALIDATE DOWNLOAD URL
        # ----------------------------------------------------

        url = metadata.get("url")

        # Never forward the authenticated session
        # to arbitrary hosts or redirects.

        if (
            not isinstance(url, str)
            or not url.startswith(
                "https://lookaside.fbsbx.com/"
            )
        ):

            raise MediaError(
                "Untrusted media URL."
            )

        # ----------------------------------------------------
        # 6.11 DOWNLOAD FILE CONTENT
        # ----------------------------------------------------

        with client.session.get(

            url,

            stream=True,

            timeout=DEFAULT_TIMEOUT,

            allow_redirects=False,

        ) as response:

            _check_response(response)

            return _save(

                response,

                Path(directory),

                mime,

                size,

                metadata.get("sha256"),

                message.sha256,

            )

    # --------------------------------------------------------
    # 6.12 ERROR HANDLING
    # --------------------------------------------------------

    except (
        requests.RequestException,
        ValueError,
        OSError,
    ):

        # Prevent sensitive URLs and access tokens
        # from appearing in error messages.

        raise MediaTransferError(
            "Unable to retrieve or store media."
        ) from None


# ============================================================
# 7. SAVE AND VALIDATE DOWNLOADED MEDIA
# ============================================================

def _save(
    response,
    directory,
    mime,
    size,
    expected_hash,
    webhook_hash,
):

    """
    Stream media into a temporary file.

    Validate:
        - HTTP content type
        - File size
        - File signature
        - SHA-256 checksum

    Publish the final file only after all
    validations succeed.
    """

    # --------------------------------------------------------
    # 7.1 CHECK HTTP CONTENT TYPE
    # --------------------------------------------------------

    content_type = (
        response.headers.get(
            "Content-Type",
            ""
        )
        .split(";")[0]
        .strip()
        .lower()
    )

    if content_type not in (
        mime,
        "application/octet-stream",
    ):

        raise MediaError(
            "Unexpected content type."
        )

    # --------------------------------------------------------
    # 7.2 CREATE DOWNLOAD DIRECTORY
    # --------------------------------------------------------

    directory.mkdir(
        parents=True,
        exist_ok=True
    )

    # --------------------------------------------------------
    # 7.3 PREPARE FILE VALIDATION
    # --------------------------------------------------------

    suffix, signature = FORMATS[mime]

    digest = hashlib.sha256()

    prefix = b""

    total = 0

    # --------------------------------------------------------
    # 7.4 CREATE TEMPORARY FILE
    # --------------------------------------------------------

    with NamedTemporaryFile(

        dir=directory,

        suffix=".part",

        delete=False,

    ) as output:

        temporary = Path(output.name)

        try:

            # ------------------------------------------------
            # 7.5 DOWNLOAD IN CHUNKS
            # ------------------------------------------------

            for chunk in response.iter_content(
                chunk_size=65536
            ):

                total += len(chunk)

                # Reject oversized downloads.

                if total > size:

                    raise MediaError(
                        "Media exceeds declared size."
                    )

                # Read the file signature.

                prefix += chunk[
                    :len(signature) - len(prefix)
                ]

                # Calculate SHA-256 progressively.

                digest.update(chunk)

                # Write to temporary storage.

                output.write(chunk)

            # ------------------------------------------------
            # 7.6 VERIFY FILE SIZE AND SIGNATURE
            # ------------------------------------------------

            if (
                total != size
                or prefix != signature
            ):

                raise MediaError(
                    "Incomplete file or incorrect signature."
                )

            # ------------------------------------------------
            # 7.7 VERIFY SHA-256 CHECKSUM
            # ------------------------------------------------

            if (

                not _matches(
                    expected_hash,
                    digest
                )

                or (

                    webhook_hash is not None

                    and not _matches(
                        webhook_hash,
                        digest
                    )

                )

            ):

                raise MediaError(
                    "Invalid media checksum."
                )

            # ------------------------------------------------
            # 7.8 CLOSE TEMPORARY FILE
            # ------------------------------------------------

            output.close()

            # ------------------------------------------------
            # 7.9 GENERATE SECURE FINAL FILENAME
            # ------------------------------------------------

            final_path = directory / (
                digest.hexdigest() + suffix
            )

            return temporary.replace(
                final_path
            )

        # ----------------------------------------------------
        # 7.10 CLEAN UP INCOMPLETE DOWNLOADS
        # ----------------------------------------------------

        finally:

            output.close()

            temporary.unlink(
                missing_ok=True
            )


# ============================================================
# END OF MODULE
# ============================================================