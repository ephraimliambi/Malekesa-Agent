"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Automated WhatsApp Webhook Security Tests

File:
    tests/test_webhook.py

Responsibilities:
    1. Validate webhook health.
    2. Validate Meta webhook verification.
    3. Test HMAC-SHA256 signature verification.
    4. Reject unauthorized requests.
    5. Reject malformed JSON payloads.
    6. Validate incoming WhatsApp events.
    7. Detect payload tampering.

All tests execute locally without contacting Meta.

============================================================
"""

import hashlib
import hmac
import json

import pytest

import app.whatsapp.webhook as webhook


# --------------------------------------------------
# TEST CONFIGURATION
# --------------------------------------------------

TEST_VERIFY_TOKEN = "malekesa_test_verify_token"
TEST_APP_SECRET = "malekesa_test_app_secret"


# --------------------------------------------------
# FLASK TEST CLIENT
# --------------------------------------------------

@pytest.fixture
def client(monkeypatch):

    monkeypatch.setattr(
        webhook,
        "VERIFY_TOKEN",
        TEST_VERIFY_TOKEN
    )

    monkeypatch.setattr(
        webhook,
        "APP_SECRET",
        TEST_APP_SECRET
    )

    monkeypatch.setitem(
        webhook.app.config,
        "TESTING",
        True
    )

    with webhook.app.test_client() as test_client:
        yield test_client


# --------------------------------------------------
# HELPER: GENERATE META SIGNATURE
# --------------------------------------------------

def generate_signature(payload: bytes) -> str:

    return "sha256=" + hmac.new(
        TEST_APP_SECRET.encode("utf-8"),
        payload,
        hashlib.sha256
    ).hexdigest()


# --------------------------------------------------
# HELPER: SEND SIGNED REQUEST
# --------------------------------------------------

def send_signed_request(client, data):

    payload = json.dumps(data).encode("utf-8")

    signature = generate_signature(payload)

    return client.post(
        "/webhook",
        data=payload,
        content_type="application/json",
        headers={
            "X-Hub-Signature-256": signature
        }
    )


# --------------------------------------------------
# HELPER: BUILD WHATSAPP EVENT
# --------------------------------------------------

def build_event(value):

    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "TEST_ACCOUNT_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": value
                    }
                ]
            }
        ]
    }


# --------------------------------------------------
# TEST 01: HEALTH ENDPOINT
# --------------------------------------------------

def test_health_endpoint(client):

    response = client.get("/health")

    assert response.status_code == 200

    data = response.get_json()

    assert data["status"] == "healthy"
    assert data["service"] == "Malekesa Agent"
    assert data["module"] == "WhatsApp Webhook"


# --------------------------------------------------
# TEST 02: VALID VERIFICATION TOKEN
# --------------------------------------------------

def test_valid_verification_token(client):

    response = client.get(
        "/webhook",
        query_string={
            "hub.mode": "subscribe",
            "hub.verify_token": TEST_VERIFY_TOKEN,
            "hub.challenge": "123456789"
        }
    )

    assert response.status_code == 200
    assert response.get_data(as_text=True) == "123456789"


# --------------------------------------------------
# TEST 03: INVALID VERIFICATION TOKEN
# --------------------------------------------------

def test_invalid_verification_token(client):

    response = client.get(
        "/webhook",
        query_string={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong_token",
            "hub.challenge": "123456789"
        }
    )

    assert response.status_code == 403


# --------------------------------------------------
# TEST 04: MISSING VERIFICATION PARAMETERS
# --------------------------------------------------

@pytest.mark.parametrize(
    "missing_parameter",
    [
        "hub.mode",
        "hub.verify_token",
        "hub.challenge"
    ]
)
def test_missing_verification_parameters(
    client,
    missing_parameter
):

    parameters = {
        "hub.mode": "subscribe",
        "hub.verify_token": TEST_VERIFY_TOKEN,
        "hub.challenge": "123456789"
    }

    parameters.pop(missing_parameter)

    response = client.get(
        "/webhook",
        query_string=parameters
    )

    assert response.status_code == 400


# --------------------------------------------------
# TEST 05: VALID META SIGNATURE
# --------------------------------------------------

def test_valid_meta_signature(client):

    data = {
        "object": "whatsapp_business_account",
        "entry": []
    }

    response = send_signed_request(client, data)

    assert response.status_code == 200

    assert response.get_json()["status"] == "EVENT_RECEIVED"


# --------------------------------------------------
# TEST 06: INVALID META SIGNATURE
# --------------------------------------------------

def test_invalid_meta_signature(client):

    payload = json.dumps({
        "object": "whatsapp_business_account",
        "entry": []
    }).encode("utf-8")

    response = client.post(
        "/webhook",
        data=payload,
        content_type="application/json",
        headers={
            "X-Hub-Signature-256": "sha256=invalid"
        }
    )

    assert response.status_code == 401

    assert response.get_json()["error"] == "Invalid signature"


# --------------------------------------------------
# TEST 07: MISSING META SIGNATURE
# --------------------------------------------------

def test_missing_meta_signature(client):

    response = client.post(
        "/webhook",
        json={
            "object": "whatsapp_business_account",
            "entry": []
        }
    )

    assert response.status_code == 401

    assert response.get_json()["error"] == "Invalid signature"


# --------------------------------------------------
# TEST 08: MALFORMED JSON
# --------------------------------------------------

def test_malformed_json(client):

    payload = b'{"object": invalid_json'

    signature = generate_signature(payload)

    response = client.post(
        "/webhook",
        data=payload,
        content_type="application/json",
        headers={
            "X-Hub-Signature-256": signature
        }
    )

    assert response.status_code == 400

    assert response.get_json()["error"] == "Invalid JSON payload"


# --------------------------------------------------
# TEST 09: INCOMING WHATSAPP TEXT MESSAGE
# --------------------------------------------------

def test_incoming_text_message(client, caplog):

    data = build_event({
        "messaging_product": "whatsapp",
        "messages": [
            {
                "from": "243000000000",
                "id": "wamid.TEST_TEXT",
                "timestamp": "1760000000",
                "type": "text",
                "text": {
                    "body": "Bonjour Malekesa Agent"
                }
            }
        ]
    })

    with caplog.at_level("INFO"):
        response = send_signed_request(client, data)

    assert response.status_code == 200

    assert response.get_json()["status"] == "EVENT_RECEIVED"

    assert "Type: text" in caplog.text


# --------------------------------------------------
# TEST 10: INCOMING WHATSAPP PDF DOCUMENT
# --------------------------------------------------

def test_incoming_document_message(client, caplog):

    data = build_event({
        "messaging_product": "whatsapp",
        "messages": [
            {
                "from": "243000000000",
                "id": "wamid.TEST_DOCUMENT",
                "timestamp": "1760000000",
                "type": "document",
                "document": {
                    "id": "TEST_MEDIA_ID",
                    "filename": "Rapport_Journalier.pdf",
                    "mime_type": "application/pdf"
                }
            }
        ]
    })

    with caplog.at_level("INFO"):
        response = send_signed_request(client, data)

    assert response.status_code == 200

    assert response.get_json()["status"] == "EVENT_RECEIVED"

    assert "Type: document" in caplog.text


# --------------------------------------------------
# TEST 11: TAMPERED REQUEST BODY
# --------------------------------------------------

def test_tampered_request_body(client):

    original_payload = json.dumps({
        "object": "whatsapp_business_account",
        "entry": []
    }).encode("utf-8")

    signature = generate_signature(original_payload)

    tampered_payload = json.dumps({
        "object": "whatsapp_business_account",
        "entry": [],
        "tampered": True
    }).encode("utf-8")

    response = client.post(
        "/webhook",
        data=tampered_payload,
        content_type="application/json",
        headers={
            "X-Hub-Signature-256": signature
        }
    )

    assert response.status_code == 401


# --------------------------------------------------
# TEST 12: WHATSAPP DELIVERY STATUS
# --------------------------------------------------

def test_delivery_status_event(client):

    data = build_event({
        "messaging_product": "whatsapp",
        "statuses": [
            {
                "id": "wamid.TEST_STATUS",
                "status": "delivered",
                "timestamp": "1760000000",
                "recipient_id": "243000000000"
            }
        ]
    })

    response = send_signed_request(client, data)

    assert response.status_code == 200

    assert response.get_json()["status"] == "EVENT_RECEIVED"


# --------------------------------------------------
# TEST 13: UNSUPPORTED WEBHOOK OBJECT
# --------------------------------------------------

def test_unsupported_webhook_object(client):

    response = send_signed_request(
        client,
        {
            "object": "unknown_object",
            "entry": []
        }
    )

    assert response.status_code == 400

    assert (
        response.get_json()["error"]
        == "Unsupported webhook object"
    )


# --------------------------------------------------
# TEST 14: INVALID ENTRY FORMAT
# --------------------------------------------------

def test_invalid_entry_format(client):

    response = send_signed_request(
        client,
        {
            "object": "whatsapp_business_account",
            "entry": "invalid_entry"
        }
    )

    assert response.status_code == 400

    assert response.get_json()["error"] == "Invalid entry format"


# --------------------------------------------------
# TEST 15: MISSING META APP SECRET
# --------------------------------------------------

def test_missing_app_secret(client, monkeypatch):

    monkeypatch.setattr(webhook, "APP_SECRET", None)

    response = send_signed_request(
        client,
        {
            "object": "whatsapp_business_account",
            "entry": []
        }
    )

    assert response.status_code == 401


# --------------------------------------------------
# TEST 16: INVALID SUBSCRIPTION MODE
# --------------------------------------------------

def test_invalid_subscription_mode(client):

    response = client.get(
        "/webhook",
        query_string={
            "hub.mode": "invalid_mode",
            "hub.verify_token": TEST_VERIFY_TOKEN,
            "hub.challenge": "123456789"
        }
    )

    assert response.status_code == 403

@pytest.fixture
def outbound(monkeypatch, tmp_path):
    from unittest.mock import Mock
    import requests
    from app.whatsapp import messages

    monkeypatch.setattr(messages, "AUTHORIZED_PHONES", {"243999123456"})
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "12345")
    monkeypatch.setitem(webhook.app.config, "WHATSAPP_DB_PATH", tmp_path / "wa.db")
    request = Mock()
    request.return_value.ok = True
    request.return_value.json.return_value = {"messages": [{"id": "wamid.sent"}]}
    monkeypatch.setattr(requests.Session, "request", request)
    return request


def incoming(mid, body="Bonjour", sender="243999123456"):
    return {"id": mid, "from": sender, "type": "text", "text": {"body": body}}


def test_signed_dispatch_once(client, outbound):
    event = build_event({"messages": [incoming("one"), incoming("two", sender="243000000000")]})
    for _ in range(2):
        assert send_signed_request(client, event).status_code == 200
    outbound.assert_called_once()
    request = outbound.call_args.kwargs
    assert request["method"] == "POST"
    assert request["url"].endswith("/12345/messages")
    assert request["json"]["to"] == "243999123456"
    assert "Bienvenue" in request["json"]["text"]["body"]


def test_retry_only_failed_reply(client, outbound):
    import requests

    outbound.side_effect = [requests.Timeout(), outbound.return_value, outbound.return_value]
    event = build_event({"messages": [incoming("a", "xyz"), incoming("b")]})
    assert send_signed_request(client, event).status_code == 503
    assert send_signed_request(client, event).status_code == 200
    bodies = [call.kwargs["json"]["text"]["body"] for call in outbound.call_args_list]
    assert len(bodies) == 3
    assert "inconnue" in bodies[0] == bodies[2]
    assert "Bienvenue" in bodies[1]


def test_fallback_requires_meta_acceptance(client, outbound):
    message = {"id": "audio", "from": "243999123456", "type": "audio"}
    outbound.return_value.json.return_value = {}
    assert send_signed_request(client, build_event({"messages": [message]})).status_code == 503
    assert "MALEKESA" in outbound.call_args.kwargs["json"]["text"]["body"]


def test_signed_media_queued_once(client, outbound):
    from contextlib import closing
    message = {"from": "243999123456", "id": "doc", "type": "document",
               "document": {"id": "567", "mime_type": "application/pdf"}}
    for _ in range(2):
        assert send_signed_request(client, build_event({"messages": [message]})).status_code == 200
    outbound.assert_not_called()
    with closing(webhook.media_worker.connect(webhook.app.config["WHATSAPP_DB_PATH"])) as db:
        assert [row["stage"] for row in db.execute("SELECT stage FROM media_jobs")] == ["download"]


def invoice_pdf(supplier):
    from io import BytesIO
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

    pdf = PdfWriter()
    page = pdf.add_blank_page(width=400, height=400)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    stream = DecodedStreamObject()
    stream.set_data((f"BT /F1 12 Tf 30 350 Td (Fournisseur: {supplier}) Tj "
                     "0 -20 Td (Date: 19/12/2026) Tj "
                     "0 -20 Td (Montant total: 125 000 CDF) Tj ET").encode())
    page[NameObject("/Contents")] = pdf._add_object(stream)
    output = BytesIO()
    pdf.write(output)
    return output.getvalue()


@pytest.mark.parametrize("caption, litres", [("", None), ("Diesel 50 L", 50), ("mazout", None)])
def test_invoice_owner_approval(client, outbound, tmp_path, monkeypatch, report_database, caption, litres):
    from app.caisse.periods import ouvrir_periode

    report_database.initialize_database()
    ouvrir_periode("Invoice week", "2026-12-14", "2026-12-20")
    from contextlib import closing
    from unittest.mock import MagicMock
    from app.whatsapp import messages, media_worker

    owner, sender = "243999123456", "243999123457"
    monkeypatch.setattr(messages, "AUTHORIZED_PHONES", {owner, sender})
    monkeypatch.setenv("WHATSAPP_OWNER_PHONE", owner)
    path = webhook.app.config["WHATSAPP_DB_PATH"]

    def post(message):
        assert send_signed_request(client, build_event({"messages": [message]})).status_code == 200

    def upload(mid, supplier):
        data = invoice_pdf(supplier)
        post({"id": mid, "type": "document", "from": sender,
              "document": {"caption": caption, "mime_type": "application/pdf", "id": "123"}})
        with webhook.WhatsAppClient() as api:
            meta, body = MagicMock(), MagicMock()
            for response in (meta, body):
                response.__enter__.return_value = response
                response.status_code = 200
            meta.json.return_value = dict(id="123", url="https://lookaside.fbsbx.com/file",
                mime_type="application/pdf", file_size=len(data), sha256=hashlib.sha256(data).hexdigest())
            body.headers = {"Content-Type": "application/pdf"}
            body.iter_content.return_value = [data]
            api.session.get = MagicMock(side_effect=[meta, body])
            assert media_worker.run_one(api, path, tmp_path)
            assert (tmp_path / (hashlib.sha256(data).hexdigest() + ".pdf")).read_bytes() == data
            assert media_worker.run_one(api, path, tmp_path)
            assert media_worker.run_one(api, path, tmp_path)

    upload("first", "Kivu")
    prompt = outbound.call_args.kwargs["json"]
    assert prompt["to"] == owner
    for value in ("Kivu", "2026-12-19", "125000 CDF", "Is this correct? Reply YES"):
        assert value in prompt["text"]["body"]
    with closing(media_worker.connect(path)) as db, closing(report_database.get_connection()) as ledger:
        post(incoming("wrong", "YES", sender))
        post(incoming("maybe", "YES please"))
        post(dict(incoming("old", "YES"), timestamp="100"))
        assert not ledger.execute("SELECT * FROM transactions").fetchall()
        post(incoming("approved", "YES"))
        row = ledger.execute("SELECT * FROM transactions").fetchone()
        assert (row["description"], row["exit_amount"], row["recorded_by"]) == ("Kivu", 125000, owner)
        count = outbound.call_count
        upload("copy", "Kivu")
        assert outbound.call_count == count
        upload("second", "Goma")
        post(incoming("approved", "YES"))
        post(incoming("declined", "NO"))
        post(incoming("late", "YES"))
        assert ledger.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 1
        totals = ledger.execute("SELECT total_expenses, balance_amount FROM financial_periods").fetchone()
        assert tuple(totals) == (125000, -125000)
        if caption:
            purchases = ledger.execute("SELECT litres, litres_missing, price_per_litre, stock_litres FROM mazout_stock").fetchall()
            assert [tuple(p) for p in purchases] == [(litres, litres is None, 2500 if litres else None, litres or 0)]
            assert ("litres missing" if litres is None else "50 L") in prompt["text"]["body"]
            if litres:
                upload("third", "Kisangani")
                post(incoming("approved-third", "YES"))
                stock = ledger.execute("SELECT stock_litres FROM mazout_stock ORDER BY transaction_id")
                assert [r[0] for r in stock] == [50, 100]
        else:
            assert row["notes"] is None
        assert db.execute("SELECT state FROM invoice_reviews WHERE job='second'").fetchone()[0] == "declined"


@pytest.mark.parametrize("bad", ["Amount: 20 USD", "Amount: 0", "Amount: 1.50", "Amount: 20\nTotal: 30"])
def test_ambiguous_invoice_no_approval(bad):
    assert webhook.approvals.extract_invoice("Supplier: Test\nDate: 2026-12-19\n" + bad) is None


@pytest.fixture
def report_database(outbound, tmp_path, monkeypatch):
    from app.database import connection

    monkeypatch.setenv("WHATSAPP_OWNER_PHONE", "243999123456")
    monkeypatch.setattr(connection, "DATABASE_DIR", tmp_path)
    monkeypatch.setattr(connection, "DATABASE_PATH", tmp_path / "ledger.db")
    return connection


@pytest.mark.parametrize("command,status,offset", [
    ("Report this week", "OPEN", 0),
    ("  report   THIS week ", "CLOSED", 6),
    ("SEMAINE", "OPEN", 3),
])
def test_weekly_report_from_core(client, outbound, report_database, command, status, offset):
    from contextlib import closing
    from datetime import date, timedelta

    report_database.initialize_database()
    start = date.today() - timedelta(days=offset)
    end = start + timedelta(days=6)
    # Synthetic period snapshot in an isolated database. No transaction is posted.
    with closing(report_database.get_connection()) as db:
        db.execute("""
            INSERT INTO financial_periods
            (period_name, start_date, end_date, total_entries, total_expenses,
             balance_amount, status, closed_at, currency)
            VALUES ('Kivu week', ?, ?, 125000, 175500, -50500, ?, ?, 'CDF')
        """, (start.isoformat(), end.isoformat(), status,
              end.isoformat() if status == "CLOSED" else None))
        event = build_event({"messages": [incoming("report", command)]})
        for _ in range(2):
            assert send_signed_request(client, event).status_code == 200
        assert db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0
    outbound.assert_called_once()
    payload = outbound.call_args.kwargs["json"]
    assert payload["to"] == "243999123456"
    body = payload["text"]["body"]
    for part in ("Kivu week", status, str(start), str(end), "Income: 125,000 CDF",
                 "Expenses: 175,500 CDF", "Balance: -50,500 CDF"):
        assert part in body


def test_report_missing_and_stale_ledger(client, outbound, report_database):
    from app.caisse import periods

    def ask(mid):
        event = build_event({"messages": [incoming(mid, "Report this week")]})
        assert send_signed_request(client, event).status_code == 200
        return outbound.call_args.kwargs["json"]["text"]["body"]

    assert "unavailable" in ask("missing")
    assert not report_database.get_database_path().exists()
    report_database.initialize_database()
    periods.ouvrir_periode("Old week", "2020-01-01", "2020-01-07")
    assert "No financial period covers" in ask("stale")


def test_report_owner_and_account_required(client, outbound, report_database, monkeypatch):
    from app.whatsapp import messages

    monkeypatch.setattr(messages, "AUTHORIZED_PHONES", {"243999123456", "243999123457"})
    monkeypatch.setattr(webhook.weekly, "weekly_report", lambda: pytest.fail("unexpected read"))
    for sender, account in [("243999123457", "12345"), ("243999123456", "99999")]:
        event = build_event({"metadata": {"phone_number_id": account},
                             "messages": [incoming("report", "Report this week", sender)]})
        assert send_signed_request(client, event).status_code == 200
    outbound.assert_not_called()


def test_sensitive_webhook_logs(client, outbound, caplog, monkeypatch):
    import logging
    from app.whatsapp.client import WhatsAppAPIError

    secret = "synthetic-private-value"
    monkeypatch.setattr(webhook, "VERIFY_TOKEN", secret)
    outbound.side_effect = WhatsAppAPIError("Bearer " + secret)
    with caplog.at_level(logging.DEBUG):
        url = "/webhook?hub.mode=subscribe&hub.verify_token=" + secret + "&hub.challenge=1"
        assert client.get(url).status_code == 200
        logging.getLogger("werkzeug").info("GET %s", url)
        logging.getLogger("urllib3.connectionpool").warning("Retrying %s", secret)
        logging.getLogger("pypdf._reader").warning("Invalid bytes %s", secret)
        event = build_event({"messages": [
            incoming("secret-id", secret, "243999987654"),
            incoming("owner-id", secret),
        ]})
        assert send_signed_request(client, event).status_code == 503
    assert "dispatch failed" in caplog.text
    for value in (secret, "243999987654", "243999123456", "secret-id", "owner-id"):
        assert value not in caplog.text


def test_unexpected_failure_sanitized(client, monkeypatch, caplog):
    def fail(_):
        raise RuntimeError("private-exception-content")

    monkeypatch.setattr(webhook, "process_messages", fail)
    monkeypatch.setitem(webhook.app.config, "PROPAGATE_EXCEPTIONS", False)
    response = send_signed_request(client, build_event({"messages": []}))
    assert response.status_code == 500
    assert "Unhandled webhook error" in caplog.text
    assert "private-exception-content" not in caplog.text + response.get_data(as_text=True)


@pytest.mark.parametrize("supplier, details, expected", [
    ("Station-service Kivu", "Litres: 12,5", 12.5),
    ("Kivu", "Type: mazout - 20 L", 20),
    ("Kivu", "Gasoil 20 L or 25 L", None),
    ("Kivu", "Carburant 2500 CDF/L", None),
])
def test_mazout_receipt_details(supplier, details, expected):
    invoice = webhook.approvals.extract_invoice(
        f"Supplier: {supplier}\nDate: 2026-12-19\nAmount: 125000 CDF\n{details}"
    )
    assert invoice["category"] == "mazout"
    assert invoice["litres"] == expected
