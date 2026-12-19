"""
============================================================
MALEKESA AGENT
============================================================

Module:
    WhatsApp Media Automated Tests

File:
    tests/test_media.py

Testing Framework:
    pytest

Responsibilities:
    1. Test successful PDF downloads.
    2. Test successful JPEG downloads.
    3. Test successful PNG downloads.
    4. Test unauthorized senders.
    5. Test invalid media IDs.
    6. Test malicious download URLs.
    7. Test file size restrictions.
    8. Test SHA-256 verification.
    9. Test network failures.
    10. Test incomplete file cleanup.

All tests are offline.

No real WhatsApp credentials are required.
No messages are transmitted to Meta.
No financial records are modified.

============================================================
"""

import base64
import hashlib

from dataclasses import replace
from unittest.mock import MagicMock

import pytest
import requests

from app.whatsapp import (
    media,
    messages,
)

from app.whatsapp.client import WhatsAppClient


# ============================================================
# 1. TEST DATA
# ============================================================

PDF = b"%PDF-1.7\nsample\n%%EOF"

URL = (
    "https://lookaside.fbsbx.com/"
    "whatsapp_business/attachments/?token=test"
)


# ============================================================
# 2. TEST ENVIRONMENT
# ============================================================

@pytest.fixture
def setup_download(
    monkeypatch,
    tmp_path,
):

    """
    Create a simulated WhatsApp API environment.

    This fixture prevents real network requests
    and protects production credentials.
    """

    # --------------------------------------------------------
    # 2.1 TEMPORARY ENVIRONMENT VARIABLES
    # --------------------------------------------------------

    monkeypatch.setenv(
        "WHATSAPP_ACCESS_TOKEN",
        "dummy"
    )

    monkeypatch.setenv(
        "WHATSAPP_PHONE_NUMBER_ID",
        "123"
    )

    # --------------------------------------------------------
    # 2.2 AUTHORIZED TEST SENDER
    # --------------------------------------------------------

    monkeypatch.setattr(

        messages,

        "AUTHORIZED_PHONES",

        {"243999123456"}

    )

    # --------------------------------------------------------
    # 2.3 CREATE WHATSAPP CLIENT
    # --------------------------------------------------------

    with WhatsAppClient() as client:

        get = MagicMock()

        monkeypatch.setattr(

            client.session,

            "get",

            get

        )

        # ----------------------------------------------------
        # 2.4 PREPARE SIMULATED DOWNLOAD
        # ----------------------------------------------------

        def prepare(
            data=PDF,
            mime="application/pdf",
        ):

            kind = (
                "image"
                if mime.startswith("image/")
                else "document"
            )

            digest = hashlib.sha256(data)

            # ------------------------------------------------
            # CREATE INCOMING WHATSAPP MESSAGE
            # ------------------------------------------------

            message = messages.parse_message(

                {

                    "from": "243999123456",

                    "id": "wamid.example",

                    "type": kind,

                    kind: {

                        "id": "567",

                        "mime_type": mime,

                        "filename": "../../unsafe.pdf",

                        "sha256": base64.b64encode(
                            digest.digest()
                        ).decode(),

                    },

                },

                phone_number_id="123",

            )

            # ------------------------------------------------
            # CREATE MOCK HTTP RESPONSES
            # ------------------------------------------------

            meta = MagicMock()

            body = MagicMock()

            for response in (
                meta,
                body,
            ):

                response.__enter__.return_value = response

                response.status_code = 200

            # ------------------------------------------------
            # MOCK MEDIA METADATA
            # ------------------------------------------------

            meta.json.return_value = {

                "id": "567",

                "url": URL,

                "file_size": len(data),

                "mime_type": mime,

                "sha256": digest.hexdigest(),

            }

            # ------------------------------------------------
            # MOCK DOWNLOADED FILE CONTENT
            # ------------------------------------------------

            body.headers = {

                "Content-Type": mime

            }

            body.iter_content.return_value = [

                data[:2],

                data[2:],

            ]

            # First request returns metadata.
            # Second request returns file content.

            get.side_effect = [

                meta,

                body,

            ]

            return (
                client,
                message,
                meta,
                body,
            )

        yield prepare


# ============================================================
# 3. SUCCESSFUL MEDIA DOWNLOAD TESTS
# ============================================================

@pytest.mark.parametrize(

    "data,mime,suffix",

    [

        (
            PDF,
            "application/pdf",
            ".pdf"
        ),

        (
            b"\xff\xd8\xffsample",
            "image/jpeg",
            ".jpg"
        ),

        (
            b"\x89PNG\r\n\x1a\nsample",
            "image/png",
            ".png"
        ),

    ],

)

def test_download(
    setup_download,
    tmp_path,
    data,
    mime,
    suffix,
):

    """
    Verify successful downloading of supported files.
    """

    client, msg, meta, body = setup_download(
        data,
        mime
    )

    path = media.download_media(

        client,

        msg,

        directory=tmp_path,

    )

    # --------------------------------------------------------
    # VERIFY SECURE FILENAME
    # --------------------------------------------------------

    expected_path = tmp_path / (

        hashlib.sha256(data).hexdigest()

        + suffix

    )

    assert path == expected_path

    # --------------------------------------------------------
    # VERIFY FILE CONTENT
    # --------------------------------------------------------

    assert path.read_bytes() == data

    # --------------------------------------------------------
    # VERIFY HTTP REQUESTS
    # --------------------------------------------------------

    calls = client.session.get.call_args_list

    assert calls[0].args[0] == (
        media.GRAPH_API_BASE_URL + "/567"
    )

    assert calls[0].kwargs["params"] == {

        "phone_number_id": "123"

    }

    assert calls[1].args == (URL,)

    assert calls[1].kwargs["stream"]

    # --------------------------------------------------------
    # VERIFY SECURITY SETTINGS
    # --------------------------------------------------------

    assert all(

        call.kwargs["allow_redirects"] is False

        and call.kwargs["timeout"]

        for call in calls

    )

    # --------------------------------------------------------
    # VERIFY AUTHENTICATION
    # --------------------------------------------------------

    assert (
        client.session.headers["Authorization"]
        == "Bearer dummy"
    )

    # --------------------------------------------------------
    # VERIFY HTTP RESPONSES ARE CLOSED
    # --------------------------------------------------------

    assert meta.__exit__.called

    assert body.__exit__.called


# ============================================================
# 4. REJECT INVALID MESSAGES BEFORE NETWORK ACCESS
# ============================================================

@pytest.mark.parametrize(

    "change",

    [

        # Unauthorized sender
        {
            "sender": "999"
        },

        # Wrong WhatsApp account
        {
            "phone_number_id": "999"
        },

        # Invalid media ID
        {
            "media_id": "../x"
        },

        # Missing media ID
        {
            "media_id": None
        },

        # Unsupported MIME type
        {
            "mime_type": "text/html"
        },

    ],

)

def test_rejected_before_network(
    setup_download,
    tmp_path,
    change,
):

    """
    Invalid messages must be rejected before
    making any external network request.
    """

    client, msg, *_ = setup_download()

    modified_message = replace(
        msg,
        **change
    )

    with pytest.raises(media.MediaError):

        media.download_media(

            client,

            modified_message,

            directory=tmp_path,

        )

    client.session.get.assert_not_called()


# ============================================================
# 5. INVALID MEDIA METADATA TESTS
# ============================================================

@pytest.mark.parametrize(

    "change",

    [

        # Insecure HTTP URL
        {
            "url": "http://lookaside.fbsbx.com/a"
        },

        # Malicious domain
        {
            "url": URL.replace(
                ".com/",
                ".com.evil/"
            )
        },

        # Misleading URL
        {
            "url": (
                "https://lookaside.fbsbx.com"
                "@evil.example/a"
            )
        },

        # Missing download URL
        {
            "url": None
        },

        # Empty file
        {
            "file_size": 0
        },

        # Boolean instead of integer
        {
            "file_size": True
        },

        # File exceeds maximum size
        {
            "file_size": media.MAX_BYTES + 1
        },

        # Incorrect media ID
        {
            "id": "999"
        },

        # Incorrect MIME type
        {
            "mime_type": "image/png"
        },

    ],

)

def test_bad_metadata(
    setup_download,
    tmp_path,
    change,
):

    """
    Reject invalid metadata before downloading
    actual file content.
    """

    client, msg, meta, _ = setup_download()

    meta.json.return_value.update(
        change
    )

    with pytest.raises(media.MediaError):

        media.download_media(

            client,

            msg,

            directory=tmp_path,

        )

    # Only the metadata request should occur.

    assert client.session.get.call_count == 1


# ============================================================
# 6. DOWNLOAD FAILURE AND CLEANUP TESTS
# ============================================================

@pytest.mark.parametrize(

    "case",

    [

        "redirect",

        "forbidden",

        "invalid_json",

        "wrong_type",

        "bad_signature",

        "truncated",

        "overflow",

        "metadata_hash",

        "webhook_hash",

        "timeout",

    ],

)

def test_failure_cleans_up(
    setup_download,
    tmp_path,
    case,
):

    """
    Verify that failed downloads never leave
    incomplete financial documents behind.
    """

    client, msg, meta, body = setup_download(

        b"<html>"

        if case == "bad_signature"

        else PDF

    )

    # --------------------------------------------------------
    # SIMULATE DIFFERENT FAILURE SCENARIOS
    # --------------------------------------------------------

    match case:

        # HTTP redirect

        case "redirect":

            body.status_code = 302

        # Access denied

        case "forbidden":

            meta.status_code = 403

        # Invalid JSON response

        case "invalid_json":

            meta.json.side_effect = ValueError()

        # Wrong HTTP content type

        case "wrong_type":

            body.headers["Content-Type"] = (
                "text/html"
            )

        # Incomplete file

        case "truncated":

            body.iter_content.return_value = [

                PDF[:-1]

            ]

        # Download exceeds declared size

        case "overflow":

            body.iter_content.return_value = [

                PDF,

                b"x",

            ]

        # Incorrect API checksum

        case "metadata_hash":

            meta.json.return_value["sha256"] = (
                "0" * 64
            )

        # Incorrect webhook checksum

        case "webhook_hash":

            msg = replace(

                msg,

                sha256="bad"

            )

        # Interrupted download

        case "timeout":

            def interrupted():

                yield PDF[:8]

                raise requests.Timeout(URL)

            body.iter_content.return_value = (
                interrupted()
            )

    # --------------------------------------------------------
    # VERIFY EXCEPTION
    # --------------------------------------------------------

    with pytest.raises(
        media.MediaError
    ) as error:

        media.download_media(

            client,

            msg,

            directory=tmp_path,

        )

    # --------------------------------------------------------
    # VERIFY SENSITIVE URL IS NOT EXPOSED
    # --------------------------------------------------------

    assert URL not in str(error.value)

    # --------------------------------------------------------
    # VERIFY TEMPORARY FILE CLEANUP
    # --------------------------------------------------------

    assert not list(
        tmp_path.iterdir()
    )


# ============================================================
# END OF TEST SUITE
# ============================================================

@pytest.mark.parametrize("fmt,mime", [
    ("PDF", "application/pdf"), ("JPEG", "image/jpeg"), ("PNG", "image/png")
])
def test_real_media_recovery(setup_download, tmp_path, fmt, mime):
    from contextlib import closing
    from io import BytesIO
    from pathlib import Path
    import json
    from PIL import Image
    from app.whatsapp import media_worker as worker
    from app.whatsapp.client import WhatsAppAPIError

    stream = BytesIO()
    Image.new("RGB", (32, 16), "blue").save(stream, format=fmt)
    data = stream.getvalue()
    client, message, meta, body = setup_download(data, mime)
    db = tmp_path / "jobs.db"
    worker.enqueue(message, db)
    worker.enqueue(message, db)
    client.session.get.side_effect = [requests.Timeout(), meta, body]
    client.send_text_message = MagicMock(side_effect=[
        WhatsAppAPIError("timeout"), {"messages": [{"id": "sent"}]}
    ])

    def step(now):
        return worker.run_one(client, db, tmp_path, now=now)

    assert step(0)
    assert not step(29)
    assert step(30)
    with closing(worker.connect(db)) as conn:
        job = conn.execute("SELECT * FROM media_jobs").fetchone()
        assert job["stage"] == "parse"
        assert Path(job["path"]).read_bytes() == data
        # Simulate a worker exiting after acquiring a lease.
        conn.execute("UPDATE media_jobs SET due=330")
    assert not step(329)
    assert step(330)
    assert step(331)
    assert not step(360)
    assert step(361)
    worker.enqueue(message, db)
    assert not step(9999)
    assert client.session.get.call_count == 3
    assert client.send_text_message.call_count == 2
    with closing(worker.connect(db)) as conn:
        job = conn.execute("SELECT * FROM media_jobs").fetchone()
        assert job["stage"] == "done"
        summary = json.loads(job["summary"])
        if fmt == "PDF":
            assert summary["pages"] == 1
        else:
            assert summary == {"width": 32, "height": 16}


def test_invalid_pdf_rejected_after_save(setup_download, tmp_path):
    from app.whatsapp import media_worker as worker
    client, message, _, _ = setup_download(b"%PDF-1.7\nnot a document")
    client.send_text_message = MagicMock(return_value={"messages": [{"id": "sent"}]})
    db = tmp_path / "jobs.db"
    worker.enqueue(message, db)
    for _ in range(3):
        assert worker.run_one(client, db, tmp_path)
    assert "illisible" in client.send_text_message.call_args.args[1]
    assert not worker.run_one(client, db, tmp_path)


def test_media_retry_exhaustion(setup_download, tmp_path):
    from contextlib import closing
    from app.whatsapp import media_worker as worker
    client, message, _, _ = setup_download()
    client.session.get.side_effect = requests.Timeout()
    db = tmp_path / "jobs.db"
    worker.enqueue(message, db)
    for now in (0, 30, 90, 210, 450):
        assert worker.run_one(client, db, tmp_path, now=now)
    assert not worker.run_one(client, db, tmp_path, now=9999)
    with closing(worker.connect(db)) as conn:
        assert conn.execute("SELECT stage FROM media_jobs").fetchone()[0] == "failed"
