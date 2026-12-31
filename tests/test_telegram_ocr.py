import hashlib
import threading
from unittest.mock import Mock

from PIL import Image

from app.whatsapp import media_worker, webhook


def test_document_retry_busy_hash_and_chunks(monkeypatch, tmp_path):
    started = threading.Event()
    resume = threading.Event()
    notified = threading.Event()
    sent = []
    report = "a" * 8000

    def download(file_id):
        assert threading.current_thread().daemon
        started.set()
        assert resume.wait(5)
        return b"same file"

    def send(chat_id, text):
        sent.append(text)
        if text == "OCR deja en cours, patiente...":
            notified.set()

    parse = Mock(return_value={"pages": 5, "ocr_used": True, "ocr_pages": 5,
                               "characters": len(report), "text_preview": report})
    monkeypatch.setattr(webhook, "TELEGRAM_AUTHORIZED_CHAT_ID", "1")
    monkeypatch.setattr(webhook, "DOWNLOAD_DIR", tmp_path)
    monkeypatch.setattr(webhook, "_completed", {})
    monkeypatch.setattr(webhook, "download_telegram_file", download)
    monkeypatch.setattr(webhook, "send_telegram_message", send)
    monkeypatch.setattr(media_worker, "parse_file", parse)
    client = webhook.app.test_client()

    def post(update, file_id):
        message = {"chat": {"id": 1}, "document": {"file_id": file_id}}
        assert client.post("/telegram", json={"update_id": update, "message": message}).status_code == 200

    def wait_done():
        assert webhook._ocr_lock.acquire(timeout=5)
        webhook._ocr_lock.release()

    try:
        post(1, "first")
        assert started.wait(5)
        post(1, "first")
        post(2, "first")
        post(3, "second")
        post(3, "second")
        assert notified.wait(5)
        assert sent == ["OCR deja en cours, patiente..."]
    finally:
        resume.set()
        wait_done()
    post(1, "first")
    post(4, "same-bytes-new-id")
    wait_done()
    parse.assert_called_once()
    assert max(map(len, sent)) <= 3500
    assert "".join(sent).endswith(report)
    assert "OCR: oui (5/5 pages)" in "".join(sent)


def test_scan_size_and_page_limits(monkeypatch, tmp_path):
    path = tmp_path / "scan.pdf"
    with Image.new("L", (2800, 400), "white") as image:
        image.save(path, save_all=True, append_images=[image] * 5)
    path = path.rename(tmp_path / (hashlib.sha256(path.read_bytes()).hexdigest() + ".pdf"))
    shapes = []

    def recognize(array):
        shapes.append(array.shape)
        return [(None, "x" * 1000, .99)], None

    monkeypatch.setattr(media_worker, "_ocr_engine", lambda: recognize)
    monkeypatch.delenv("TELEGRAM_OCR_MAX_PAGES", raising=False)
    monkeypatch.setenv("MEDIA_OCR_MAX_PAGES", "2")
    result = media_worker.parse_file(path, telegram=True)
    assert result["pages"] == 6 and result["ocr_pages"] == 0
    assert result["failed_pages"] == [1, 2, 3, 4, 5]
    assert result["skipped_pages"] == [6]
    assert result["characters"] == 5004 and not result["text_preview"]
    assert media_worker.parse_file(path)["failed_pages"] == [1, 2]
    assert shapes == [(200, 1400, 3)] * 7
