"""Read the Financial Core's current seven-day period for WhatsApp."""
import sqlite3
from datetime import date
from decimal import Decimal

from app.caisse import periods, reports
from app.database import connection

UNAVAILABLE = "Weekly report unavailable. Please check the Financial Core database."


def weekly_report():
    # The core connection creates missing files. Keep report requests read-only.
    if not connection.get_database_path().is_file():
        return UNAVAILABLE

    today = date.today().isoformat()
    try:
        matches = [
            period for period in periods.lister_periodes()
            if period["start_date"] <= today <= period["end_date"]
        ]
        if not matches:
            return f"No financial period covers {today}. No weekly report is available."
        if len(matches) != 1:
            return "Multiple financial periods cover today. Please check the period dates."
        report = reports.get_rapport_financier(matches[0]["id"])
    except (sqlite3.Error, OSError, ValueError):
        return UNAVAILABLE

    def money(value):
        if report["currency"] == "USD":
            return f"{Decimal(value) / 100:,.2f} USD"
        return f"{value:,} {report['currency']}"

    return (
        f"*Weekly report* — {report['business_name']}\n"
        f"{report['period_name']} ({report['status']})\n"
        f"{report['start_date']} to {report['end_date']}\n\n"
        f"Income: {money(report['total_entries'])}\n"
        f"Expenses: {money(report['total_expenses'])}\n"
        f"*Balance: {money(report['balance_amount'])}*"
    )
