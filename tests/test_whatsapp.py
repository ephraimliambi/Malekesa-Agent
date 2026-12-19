from unittest.mock import Mock

import pytest
import requests

import whatsapp

@pytest.fixture
def post(monkeypatch, tmp_path):
    monkeypatch.setattr(whatsapp, "__file__", str(tmp_path / "whatsapp.py"))
    # Clear both old + new names so tests start clean
    for name in (
        "META_APP_ID",
        "WHATSAPP_PHONE_ID",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_TEST_NUMBER",
        "WHATSAPP_TEST_PHONE_NUMBER",
        "WHATSAPP_TOKEN",
        "WHATSAPP_ACCESS_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text(
        "META_APP_ID=123\nWHATSAPP_PHONE_NUMBER_ID=456\nWHATSAPP_TEST_PHONE_NUMBER=+15550100999\n"
    )
    mock = Mock()
    monkeypatch.setattr(whatsapp.requests, "post", mock)
    return mock

def test_missing_token_logs_without_network(post, tmp_path, caplog):
    with caplog.at_level("INFO"):
        assert whatsapp.send_weekly_report(tmp_path / "weekly.pdf") is None
    post.assert_not_called()
    assert whatsapp.CAPTION in caplog.text
    assert "weekly.pdf" not in caplog.text
    assert "15550100999" not in caplog.text

def test_document_delivery(post, tmp_path, monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    pdf = tmp_path / "weekly.pdf"
    pdf.write_bytes(b"%PDF-test")

    def respond(url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer test-token"
        assert kwargs["timeout"] > 0
        response = Mock()
        if url.endswith("/456/media"):
            filename, stream, mime = kwargs["files"]["file"]
            assert (filename, stream.read(), mime) == (pdf.name, pdf.read_bytes(), "application/pdf")
            response.json.return_value = {"id": "media-id"}
        else:
            assert url.endswith("/456/messages")
            payload = kwargs["json"]
            assert payload["to"] == "15550100999"
            assert payload["type"] == "document"
            assert payload["document"]["id"] == "media-id"
            response.json.return_value = {"messages": [{"id": "message-id"}]}
        return response

    post.side_effect = respond
    assert whatsapp.send_weekly_report(pdf) == "message-id"
    assert post.call_count == 2

def test_upload_failure_stops_delivery(post, tmp_path, monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    pdf = tmp_path / "weekly.pdf"
    pdf.write_bytes(b"%PDF-test")
    post.return_value.raise_for_status.side_effect = requests.HTTPError
    with pytest.raises(requests.HTTPError):
        whatsapp.send_weekly_report(pdf)
    post.assert_called_once()