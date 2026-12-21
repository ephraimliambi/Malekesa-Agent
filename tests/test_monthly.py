from contextlib import closing
from datetime import date

import pytest
from pypdf import PdfReader

from app.caisse import periods, transactions
from app.caisse.monthly import generate_monthly_pdf
from app.database import connection
from app.whatsapp import approvals, media_worker


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "synthetic.db"
    monkeypatch.setattr(connection, "DATABASE_DIR", tmp_path)
    monkeypatch.setattr(connection, "DATABASE_PATH", path)
    connection.initialize_database()
    return path


def test_monthly_pdf(ledger, tmp_path):
    period = periods.ouvrir_periode("Test", "2026-11-30", "2026-12-06")
    transactions.ajouter_transaction(period, "2026-12-01", "ENTREE", "Sales", entry_amount=500000)
    transactions.ajouter_transaction(period, "2026-12-03", "SORTIE", "Repairs", exit_amount=25000)
    with closing(media_worker.connect(tmp_path / "reviews.db")) as db:
        db.execute("ATTACH DATABASE ? AS ledger", (str(ledger),))
        for day, cost, volume in [("2026-11-30", 25000, 10), ("2026-12-01", 125000, 50),
                                  ("2026-12-06", 50000, None)]:
            assert approvals._post_expense(db, dict(invoice_date=day, supplier="Test station",
                digest=day, amount=cost, owner="test", category="mazout", litres=volume))
    output = tmp_path / "monthly.pdf"
    generate_monthly_pdf(ledger, output, date(2026, 12, 1))
    pdf = PdfReader(output, strict=True)
    assert len(pdf.pages) == 1
    text = " ".join(pdf.pages[0].extract_text().split())
    for item in ["Monthly summary December 2026", "Transactions 4", "Total income 500,000 CDF",
                 "Total expenses 200,000 CDF", "Caisse balance for the month 300,000 CDF",
                 "Mazout purchases 2", "Purchase cost included in expenses 175,000 CDF",
                 "Confirmed litres purchased 50.000 L", "Mazout stock at month end 60.000 L",
                 "through month end 1", "Stock is incomplete"]:
        assert item in text


def test_empty_month_without_mazout_view(ledger, tmp_path):
    period = periods.ouvrir_periode("Test", "2027-01-01", "2027-01-07")
    transactions.ajouter_transaction(period, "2027-01-01", "ENTREE", "Sales", entry_amount=100)
    output = tmp_path / "empty.pdf"
    generate_monthly_pdf(ledger, output, date(2026, 12, 1))
    text = " ".join(PdfReader(output, strict=True).pages[0].extract_text().split())
    assert "Total income 0 CDF" in text
    assert "Mazout stock at month end 0.000 L" in text
