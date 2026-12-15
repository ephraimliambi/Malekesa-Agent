# tests/test_reports.py
import pytest

from app.caisse import reports

def test_rapport_financier_ok(monkeypatch):
    monkeypatch.setattr(
        reports.periods, "get_period",
        lambda period_id: {
            "id": 1,
            "period_name": "Semaine 01 - 2026",
            "start_date": "2026-12-14",
            "end_date": "2026-12-20",
            "status": "CLOSED",
            "currency": "CDF",
            "closed_at": "2026-12-20T18:00:00",
        },
    )
    monkeypatch.setattr(
        reports.transactions, "get_period_totals",
        lambda period_id: {"total_entries": 1000, "total_expenses": 200, "balance_amount": 800},
    )

    report = reports.get_rapport_financier(1)

    assert report["period_id"] == 1
    assert report["balance_amount"] == 800
    assert report["financial_result"] == "BENEFICE"
    assert report["closed_at"] == "2026-12-20T18:00:00"

def test_rapport_allocations_incomplete(monkeypatch):
    monkeypatch.setattr(
        reports.periods, "get_period",
        lambda period_id: {
            "id": 1,
            "period_name": "Semaine 01 - 2026",
            "status": "OPEN",
            "currency": "CDF",
        },
    )
    monkeypatch.setattr(
        reports.transactions, "get_period_totals",
        lambda period_id: {"total_entries": 1000, "total_expenses": 200, "balance_amount": 800},
    )
    # Only 2 allocations, not 8 -> INCOMPLETE
    monkeypatch.setattr(
        reports.periods, "get_allocations",
        lambda period_id: [
            {"allocation_amount": 100},
            {"allocation_amount": 100},
        ],
    )

    report = reports.get_rapport_allocations(1)

    assert report["allocation_status"] == "INCOMPLETE"
    assert report["is_reconciled"] is False
    assert report["allocation_count"] == 2
    assert report["allocation_total"] == 200

def test_period_not_found_raises_value_error(monkeypatch):
    monkeypatch.setattr(reports.periods, "get_period", lambda period_id: None)

    with pytest.raises(ValueError, match="introuvable"):
        reports.get_rapport_financier(999)

@pytest.mark.parametrize("invalid_id", [0, -1, True, 1.5, "1", None])
def test_invalid_period_id_raises_value_error(invalid_id):
    with pytest.raises(ValueError):
        reports.get_rapport_financier(invalid_id)

def test_financial_history(monkeypatch):
    period_rows = [
        {
            "id": 2,
            "period_name": "Semaine 02 - 2026",
            "start_date": "2026-12-21",
            "end_date": "2026-12-27",
            "status": "OPEN",
            "currency": "CDF",
        },
        {
            "id": 1,
            "period_name": "Semaine 01 - 2026",
            "start_date": "2026-12-14",
            "end_date": "2026-12-20",
            "status": "CLOSED",
            "currency": "CDF",
        },
    ]

    monkeypatch.setattr(
        reports.periods, "lister_periodes",
        lambda status=None: period_rows,
    )
    totals_by_id = {
        2: {"total_entries": 300, "total_expenses": 50, "balance_amount": 250},
        1: {"total_entries": 1000, "total_expenses": 200, "balance_amount": 800},
    }
    monkeypatch.setattr(
        reports.transactions, "get_period_totals",
        lambda period_id: totals_by_id[period_id],
    )

    history = reports.get_historique_financier()

    assert len(history) == 2
    assert history[0]["period_id"] == 2
    assert history[0]["balance_amount"] == 250
    assert history[1]["period_id"] == 1
    assert history[1]["financial_result"] == "BENEFICE"

def test_history_passes_status_filter(monkeypatch):
    received = {}

    def fake_list(status=None):
        received["status"] = status
        return []

    monkeypatch.setattr(reports.periods, "lister_periodes", fake_list)

    assert reports.get_historique_financier("CLOSED") == []
    assert received["status"] == "CLOSED"

def test_history_raises_if_period_totals_missing(monkeypatch):
    monkeypatch.setattr(
        reports.periods,
        "lister_periodes",
        lambda status=None: [
            {
                "id": 3,
                "period_name": "Semaine 03",
                "start_date": "2026-12-28",
                "end_date": "2027-01-03",
                "status": "OPEN",
                "currency": "CDF",
            }
        ],
    )
    monkeypatch.setattr(
        reports.transactions, "get_period_totals", lambda period_id: None
    )

    with pytest.raises(RuntimeError, match="totaux"):
        reports.get_historique_financier()