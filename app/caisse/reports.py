# app/caisse/reports.py
from app.caisse import periods
from app.caisse import transactions

def _validate_period_id(period_id) -> int:
    # bool is a subclass of int in Python, so reject it explicitly
    if isinstance(period_id, bool) or not isinstance(period_id, int):
        raise ValueError(f"L'identifiant de période est invalide: {period_id!r}")
    if period_id <= 0:
        raise ValueError(f"L'identifiant de période est invalide: {period_id}")
    return period_id

def _financial_result(balance: int) -> str:
    if balance > 0:
        return "BENEFICE"
    if balance < 0:
        return "DEFICIT"
    return "EQUILIBRE"

def _allocation_status(status: str, balance: int, allocations: list) -> str:
    total = sum(int(item["allocation_amount"]) for item in allocations)
    if len(allocations) == 8 and total == balance:
        return "COMPLETE"
    return "INCOMPLETE"

def get_rapport_financier(period_id: int) -> dict:
    period_id = _validate_period_id(period_id)

    period = periods.get_period(period_id)
    if period is None:
        raise ValueError(f"La période financière {period_id} est introuvable.")

    totals = transactions.get_period_totals(period_id)
    if totals is None:
        raise ValueError(f"Les totaux de la période {period_id} sont introuvables.")

    total_entries = int(totals["total_entries"])
    total_expenses = int(totals["total_expenses"])
    balance = total_entries - total_expenses

    return {
        "period_id": period_id,
        "period_name": period["period_name"],
        "start_date": period["start_date"],
        "end_date": period["end_date"],
        "status": period["status"],
        "currency": period["currency"],
        "total_entries": total_entries,
        "total_expenses": total_expenses,
        "balance_amount": balance,
        "financial_result": _financial_result(balance),
        "closed_at": period.get("closed_at"),
    }

def get_rapport_allocations(period_id: int) -> dict:
    """
    Return the persisted allocation breakdown for a period.

    No allocation is estimated or generated here. An OPEN period normally
    has no allocation records until fermer_periode() succeeds.
    """
    period_id = _validate_period_id(period_id)

    period = periods.get_period(period_id)
    if period is None:
        raise ValueError(f"La période financière {period_id} est introuvable.")

    totals = transactions.get_period_totals(period_id)
    if totals is None:
        raise ValueError(f"Les totaux de la période {period_id} sont introuvables.")

    total_entries = int(totals["total_entries"])
    total_expenses = int(totals["total_expenses"])
    balance = total_entries - total_expenses

    allocations = periods.get_allocations(period_id)
    allocation_total = sum(
        int(item["allocation_amount"]) for item in allocations
    )

    return {
        "period_id": period_id,
        "period_name": period["period_name"],
        "status": period["status"],
        "currency": period["currency"],
        "balance_amount": balance,
        "financial_result": _financial_result(balance),
        "allocations": allocations,
        "allocation_count": len(allocations),
        "allocation_total": allocation_total,
        "is_reconciled": (
            len(allocations) == 8 and allocation_total == balance
        ),
        "allocation_status": _allocation_status(
            period["status"], balance, allocations
        ),
    }

def get_historique_financier(status: str | None = None) -> list[dict]:
    """
    Return financial summaries for periods, newest first.

    status may be OPEN, CLOSED, or None. Ordering and status validation
    are delegated to periods.lister_periodes().
    """
    period_rows = periods.lister_periodes(status)
    history = []

    for period in period_rows:
        period_id = int(period["id"])
        totals = transactions.get_period_totals(period_id)

        if totals is None:
            raise RuntimeError(
                f"Impossible de récupérer les totaux de la période {period_id}."
            )

        total_entries = int(totals["total_entries"])
        total_expenses = int(totals["total_expenses"])
        balance = total_entries - total_expenses

        history.append(
            {
                "period_id": period_id,
                "period_name": period["period_name"],
                "start_date": period["start_date"],
                "end_date": period["end_date"],
                "status": period["status"],
                "currency": period["currency"],
                "total_entries": total_entries,
                "total_expenses": total_expenses,
                "balance_amount": balance,
                "financial_result": _financial_result(balance),
            }
        )

    return history

# English aliases make the public API convenient for integrations.
get_financial_report = get_rapport_financier
get_allocation_report = get_rapport_allocations
get_financial_history = get_historique_financier