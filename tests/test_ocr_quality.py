import hashlib
import json
from unittest.mock import Mock

import pytest
from PIL import Image

from app.whatsapp import media_worker, webhook
from app.whatsapp.ocr_quality import NUMBER, assess, money_tokens

CLEAN = ("FICHE DE SUIVI LIVRE DE CAISSE DATE JOUR CLIENTS POIDS EN KG "
         "ENTRÉE SORTIE SOLDE OBSERVATION MERCREDI DIMANCHE 1.583.550 88.200")


@pytest.mark.parametrize("value", [
    "1.583.550", "88.200", "0", "120,50", "1250", "2026", "29",
    "2500.00", "800.00", "2500,00", "2 500,00", "2.500,00", "1 250.00",
])
def test_valid_number(value):
    assert NUMBER.fullmatch(value)
    assert list(money_tokens(value)) == [value]


@pytest.mark.parametrize("value", ["11.00D", "711.p0", "3o.250", "1360-752", "1o5o", "12a34"])
def test_invalid_number(value):
    assert not NUMBER.fullmatch(value)
    assert not assess(CLEAN + " " + value, 99)["passed"]


def test_dates_excluded_from_amount_accuracy():
    dates = "29/12/2026 29/12/26 DATE:29/12/2026LUNDI MARDI30/12/2026"
    assert assess(dates, 99)["numeric_pct"] is None
    assert assess(dates + " 2 500,00 11.00D", 99)["numeric_pct"] == 50
    assert assess("31/02/2026 800.00", 99)["numeric_pct"] == 50


def test_joined_ocr_labels_and_weekdays():
    text = ("FICHE DE SUIVIDE CAISSE\nDATE:29/12/2026LUNDI\nCLIENTS: RIZRIE\n"
            "POIDS:1250.00\nENTREE:2500.00\nSORTIE:800.00\nMARDI30/12/26\nSOLDE: 1700.00")
    result = assess(text, 99)
    assert result["passed"] and result["numeric_pct"] == 100
    assert result["text"] == text
    assert not assess(text + "\nSOLDE:11.00D", 99)["passed"]


def test_quality():
    assert assess(CLEAN, 91)["passed"]
    assert "ENTREE" in assess(CLEAN, 91)["hits"]
    assert not assess(CLEAN, 40)["passed"]
    assert not assess("MARCERDI DIMANCE 11.00D 711.p0 3o.250", 99)["passed"]
    assert not assess(CLEAN + " 五 计 号 了", 99)["passed"]
    assert not assess(CLEAN + " 11.00D", 99)["passed"]
    assert not assess("normal " * 20 + "88.200", 99)["passed"]


def test_bad_page_blocks_document(monkeypatch, tmp_path):
    path = tmp_path / "input.pdf"
    with Image.new("L", (100, 100)) as image:
        image.save(path, save_all=True, append_images=[image])
    content = path.read_bytes()
    path = path.rename(tmp_path / (hashlib.sha256(content).hexdigest() + ".pdf"))
    bad = CLEAN + " 五 11.00D"
    recognize = Mock(side_effect=[([(None, text, .95)], None) for text in [CLEAN, bad]*2])
    monkeypatch.setattr(media_worker, "_ocr_engine", lambda: recognize)
    monkeypatch.setenv("TELEGRAM_OCR_MAX_PAGES", "5")
    extract = Mock(side_effect=AssertionError("Untrusted amounts"))
    monkeypatch.setattr(media_worker.approvals, "extract_invoice", extract)
    result = media_worker.parse_file(path, telegram=True)
    assert result["ocr_pages"] == 1 and result["failed_pages"] == [2]
    assert not result["invoice"] and not result["text_preview"]
    audit = json.loads(path.with_suffix(".ocr.json").read_text(encoding="utf-8"))
    assert audit[1]["text"] == bad and audit[1]["confidence"] == 95
    sent = []
    monkeypatch.setattr(webhook, "DOWNLOAD_DIR", tmp_path)
    monkeypatch.setattr(webhook, "download_telegram_file", lambda _: content)
    monkeypatch.setattr(webhook, "send_telegram_message", lambda _, text: sent.append(text))
    monkeypatch.setattr(webhook, "_finish_document", Mock())
    monkeypatch.setattr(webhook, "_processing", set())
    monkeypatch.setattr(webhook, "_completed", {})
    webhook._process_document(1, {"file_id": "file"}, set())
    assert sent[0] == "OCR en cours"
    assert "1/2" in sent[1] and "validation manuelle" in sent[1].lower()
    assert "五" not in sent[1] and "11.00D" not in sent[1]
    extract.assert_not_called()


def test_rizrie_real_pdf():
    import os
    from pathlib import Path
    from pypdf import PdfReader

    path = Path(os.getenv("RIZRIE_PDF", "test_files/fiche suivi caisse Rizrie.pdf"))
    if not path.is_file():
        pytest.skip("Private Rizrie fixture missing. Set RIZRIE_PDF to its local path.")
    with path.open("rb") as stream:
        pdf = PdfReader(stream, strict=True)
        assert len(pdf.pages) == 5
        for page in pdf.pages:
            result = media_worker._ocr_page(page)
            assert result["characters"] > 0
            assert not result["passed"]
