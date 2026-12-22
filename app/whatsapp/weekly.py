"""Read the Financial Core's current seven-day period for WhatsApp."""
import sqlite3
from datetime import date
from decimal import Decimal

from app.caisse import periods, reports
from app.database import connection

UNAVAILABLE = "Weekly report unavailable. Please check the Financial Core database."

def _current_report():
    if not connection.get_database_path().is_file():
        return None, UNAVAILABLE
    today = date.today().isoformat()
    try:
        matches = [
            period for period in periods.lister_periodes()
            if period["start_date"] <= today <= period["end_date"]
        ]
        if not matches:
            return None, f"No financial period covers {today}. No weekly report is available."
        if len(matches) != 1:
            return None, "Multiple financial periods cover today. Please check the period dates."
        report = reports.get_rapport_financier(matches[0]["id"])
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        return None, UNAVAILABLE
    return report, None

def _money(report, value):
    if report["currency"] == "USD":
        return f"{Decimal(value) / 100:,.2f} USD"
    return f"{value:,} {report['currency']}"

def weekly_report():
    report, error = _current_report()
    if error:
        return error
    return (
        f"*Weekly report* - {report['business_name']}\n"
        f"{report['period_name']} ({report['status']})\n"
        f"{report['start_date']} to {report['end_date']}\n\n"
        f"Income: {_money(report, report['total_entries'])}\n"
        f"Expenses: {_money(report, report['total_expenses'])}\n"
        f"*Balance: {_money(report, report['balance_amount'])}*"
    )

def solde_report():
    report, error = _current_report()
    if error:
        return error
    return (
        f"Solde actuel: {_money(report, report['balance_amount'])}\n"
        f"Periode: {report['period_name']} ({report['start_date']} au {report['end_date']})\n"
        f"Recettes: {_money(report, report['total_entries'])}\n"
        f"Depenses: {_money(report, report['total_expenses'])}"
    )

def statut_report():
    report, error = _current_report()
    if error:
        return error
    return (
        f"Statut financier - {report['business_name']}\n"
        f"{report['period_name']} ({report['status']})\n"
        f"{report['start_date']} au {report['end_date']}\n\n"
        f"Recettes: {_money(report, report['total_entries'])}\n"
        f"Depenses: {_money(report, report['total_expenses'])}\n"
        f"Solde: {_money(report, report['balance_amount'])}"
    )