"""Run python -m app.caisse.monthly [YYYY-MM] for a local monthly PDF."""
import argparse
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from app.config.settings import CONFIG
from app.database.connection import get_database_path


def generate_monthly_pdf(database: Path, output: Path, month: date) -> None:
    start = month.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    bounds = (start.isoformat(), end.isoformat())
    if output.suffix.lower() != ".pdf" or database.resolve() == output.resolve():
        raise ValueError("Choose a separate PDF output file")

    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        count, income, expenses = db.execute("""
            SELECT COUNT(*), COALESCE(SUM(entry_amount),0), COALESCE(SUM(exit_amount),0)
            FROM transactions WHERE transaction_date >= ? AND transaction_date < ?
              AND currency = 'CDF'
        """, bounds).fetchone()
        purchases = cost = litres = stock = missing = 0
        # The approval flow creates this view on the first mazout purchase.
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='mazout_stock'").fetchone():
            purchases, cost, litres, stock, missing = db.execute("""
                SELECT COUNT(*) FILTER (WHERE transaction_date >= ?1),
                       COALESCE(SUM(cost_cdf) FILTER (WHERE transaction_date >= ?1),0),
                       TOTAL(litres) FILTER (WHERE transaction_date >= ?1),
                       TOTAL(litres), COUNT(*) FILTER (WHERE litres IS NULL)
                FROM mazout_stock WHERE transaction_date < ?2
            """, bounds).fetchone()

    pdf = Canvas(str(output), pagesize=A4)
    pdf.setTitle(f"Monthly summary - {start:%Y-%m}")
    pdf.setFillColorRGB(.06, .20, .25)
    pdf.rect(0, 690, A4[0], 152, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(44, 790, CONFIG["business_name"])
    pdf.setFont("Helvetica-Bold", 28)
    pdf.drawString(44, 737, "Monthly summary")
    pdf.setFont("Helvetica", 16)
    pdf.drawRightString(550, 738, start.strftime("%B %Y"))

    def section(y, heading, rows):
        pdf.setFillColorRGB(.02, .40, .37)
        pdf.setFont("Helvetica-Bold", 15)
        pdf.drawString(44, y, heading)
        for label, value in rows:
            y -= 41
            pdf.setFillColorRGB(.06, .20, .25)
            pdf.setFont("Helvetica", 12)
            pdf.drawString(44, y, label)
            pdf.setFont("Helvetica-Bold", 12)
            pdf.drawRightString(550, y, value)
            pdf.setStrokeColorRGB(.84, .89, .89)
            pdf.line(44, y-12, 550, y-12)

    section(636, "Caisse", [
        ("Transactions", str(count)),
        ("Total income", f"{income:,} CDF"),
        ("Total expenses", f"{expenses:,} CDF"),
        ("Caisse balance for the month", f"{income-expenses:,} CDF"),
    ])
    section(410, "Mazout", [
        ("Mazout purchases", str(purchases)),
        ("Purchase cost included in expenses", f"{cost:,} CDF"),
        ("Confirmed litres purchased", f"{litres:,.3f} L"),
        ("Mazout stock at month end", f"{stock:,.3f} L"),
        ("Purchases awaiting litres through month end", str(missing)),
    ])
    pdf.setFont("Helvetica", 11)
    pdf.drawString(44, 143, "Stock includes confirmed purchases through month end. Consumption is not tracked.")
    if missing:
        pdf.drawString(44, 122, "Stock is incomplete until the owner confirms the missing quantities.")
    pdf.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("month", nargs="?", help="YYYY-MM (defaults to previous month)")
    arg = parser.parse_args().month
    month = date.fromisoformat(arg + "-01") if arg else date.today().replace(day=1) - timedelta(days=1)
    generate_monthly_pdf(get_database_path(), Path(f"monthly-{month:%Y-%m}.pdf"), month)
