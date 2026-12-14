"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Financial Period Management - Option B: Cumulative Allocation

File:
    app/caisse/periods.py

Accounting rules:
    - One period = one week (seven consecutive days).
    - One period = one closing.
    - One period = eight official allocations.
    - Allocation base = total entries - total expenses.
    - Current operating currency = CDF only.
    - CDF amounts are stored as whole francs (INTEGER).

Responsibilities:
    - Open and retrieve weekly financial periods.
    - Register transactions inside an open period.
    - Calculate and record the eight cumulative allocations.
    - Close a period atomically.
    - Retrieve period history and financial summaries.

The database schema remains the final authority for constraints.
All write operations use the transaction() context manager.

============================================================
"""

import re
from datetime import date, datetime
from typing import Any

from app.database.connection import get_connection, transaction


# ============================================================
# 1. CONFIGURATION
# ============================================================

DEFAULT_CURRENCY = "CDF"
EXPECTED_ALLOCATION_COUNT = 8
EXPECTED_TOTAL_BASIS_POINTS = 10_000

VALID_TRANSACTION_TYPES = {"ENTREE", "SORTIE", "MIXTE"}


# ============================================================
# 2. INPUT VALIDATION HELPERS
# ============================================================

def _validate_iso_date(value: str, field_name: str) -> date:
    """Validate a date in strict YYYY-MM-DD format."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} doit être une date YYYY-MM-DD.")

    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"{field_name} invalide : {value!r}. Format attendu : YYYY-MM-DD."
        ) from exc

    if parsed.isoformat() != value:
        raise ValueError(
            f"{field_name} doit respecter exactement le format YYYY-MM-DD."
        )

    return parsed


def _validate_cdf_amount(value: Any, field_name: str) -> int:
    """
    Validate a CDF amount as a non-negative whole number.

    Reject bool, float, Decimal fractions, and numeric strings:
    silently truncating a financial amount is not acceptable.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"{field_name} doit être un nombre entier de francs CDF."
        )

    if value < 0:
        raise ValueError(f"{field_name} ne peut pas être négatif.")

    return value


def _row_to_dict(row):
    """Convert sqlite3.Row to a regular dictionary."""
    return dict(row) if row is not None else None


# ============================================================
# 3. OPEN A FINANCIAL PERIOD
# ============================================================

def ouvrir_periode(
    period_name: str,
    start_date: str,
    end_date: str,
    currency: str = DEFAULT_CURRENCY,
) -> int:
    """
    Create a new OPEN seven-day financial period.

    Example:
        ouvrir_periode(
            "Semaine 01 - 2026",
            "2026-12-14",
            "2026-12-20"
        )

    The schema enforces period-name uniqueness, seven-day
    duration, valid dates, and no overlapping periods.
    The current application workflow accepts CDF only.
    """
    if not isinstance(period_name, str) or not period_name.strip():
        raise ValueError("Le nom de la période est obligatoire.")

    start = _validate_iso_date(start_date, "start_date")
    end = _validate_iso_date(end_date, "end_date")

    if (end - start).days != 6:
        raise ValueError("Une période financière doit contenir exactement 7 jours.")

    if currency != DEFAULT_CURRENCY:
        raise ValueError("La devise actuellement autorisée dans Malekesa Agent est CDF.")

    with transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO financial_periods
                (period_name, start_date, end_date, currency, status)
            VALUES (?, ?, ?, ?, 'OPEN')
            """,
            (period_name.strip(), start_date, end_date, DEFAULT_CURRENCY),
        )
        return cursor.lastrowid


# ============================================================
# 4. REGISTER A TRANSACTION IN A PERIOD
# ============================================================

def ajouter_transaction(
    period_id: int,
    transaction_date: str,
    transaction_type: str,
    description: str,
    entry_amount: int = 0,
    exit_amount: int = 0,
    currency: str = DEFAULT_CURRENCY,
    reference: str | None = None,
    recorded_by: str | None = None,
    notes: str | None = None,
) -> int:
    """
    Register a transaction in an OPEN period.

    Types:
        ENTREE: entry_amount > 0 and exit_amount = 0
        SORTIE: exit_amount > 0 and entry_amount = 0
        MIXTE:  both amounts > 0

    Financial period totals are recalculated by schema triggers.
    Do not update total_entries, total_expenses, or balance_amount
    manually in application code.
    """
    if isinstance(period_id, bool) or not isinstance(period_id, int) or period_id <= 0:
        raise ValueError("period_id doit être un identifiant entier positif.")

    transaction_day = _validate_iso_date(
        transaction_date, "transaction_date"
    )

    if transaction_type not in VALID_TRANSACTION_TYPES:
        raise ValueError(
            "transaction_type doit être ENTREE, SORTIE ou MIXTE."
        )

    if not isinstance(description, str) or not description.strip():
        raise ValueError("La description de la transaction est obligatoire.")

    entries = _validate_cdf_amount(entry_amount, "entry_amount")
    expenses = _validate_cdf_amount(exit_amount, "exit_amount")

    if currency != DEFAULT_CURRENCY:
        raise ValueError("La devise actuellement autorisée est CDF.")

    if entries == 0 and expenses == 0:
        raise ValueError("Une transaction doit contenir un montant positif.")

    if transaction_type == "ENTREE" and not (entries > 0 and expenses == 0):
        raise ValueError("ENTREE exige entry_amount > 0 et exit_amount = 0.")

    if transaction_type == "SORTIE" and not (expenses > 0 and entries == 0):
        raise ValueError("SORTIE exige exit_amount > 0 et entry_amount = 0.")

    if transaction_type == "MIXTE" and not (entries > 0 and expenses > 0):
        raise ValueError("MIXTE exige deux montants positifs.")

    with transaction() as conn:
        period = conn.execute(
            """
            SELECT id, start_date, end_date, status, currency
            FROM financial_periods
            WHERE id = ?
            """,
            (period_id,),
        ).fetchone()

        if period is None:
            raise ValueError(f"Période {period_id} introuvable.")

        if period["status"] != "OPEN":
            raise ValueError(f"La période {period_id} n'est pas ouverte.")

        if period["currency"] != DEFAULT_CURRENCY:
            raise ValueError("La période n'est pas configurée en CDF.")

        if not (period["start_date"] <= transaction_day.isoformat() <= period["end_date"]):
            raise ValueError(
                "La date de transaction doit être comprise dans la période."
            )

        cursor = conn.execute(
            """
            INSERT INTO transactions
                (
                    period_id,
                    transaction_date,
                    transaction_type,
                    description,
                    entry_amount,
                    exit_amount,
                    currency,
                    reference,
                    recorded_by,
                    notes
                )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                period_id,
                transaction_day.isoformat(),
                transaction_type,
                description.strip(),
                entries,
                expenses,
                DEFAULT_CURRENCY,
                reference,
                recorded_by,
                notes,
            ),
        )

        return cursor.lastrowid


# ============================================================
# 5. RETRIEVE FINANCIAL PERIODS
# ============================================================

def get_period(period_id: int) -> dict | None:
    """Return one financial period as a dictionary, or None."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM financial_periods WHERE id = ?",
            (period_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def get_open_period() -> dict | None:
    """
    Return the currently open period, or None.

    The schema permits multiple non-overlapping OPEN periods,
    so this function returns the earliest-starting open period.
    """
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT *
            FROM financial_periods
            WHERE status = 'OPEN'
            ORDER BY start_date ASC, id ASC
            LIMIT 1
            """
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def lister_periodes(status: str | None = None) -> list[dict]:
    """Return periods ordered from newest to oldest."""
    if status is not None and status not in {"OPEN", "CLOSED"}:
        raise ValueError("status doit être OPEN, CLOSED ou None.")

    conn = get_connection()
    try:
        if status is None:
            rows = conn.execute(
                """
                SELECT *
                FROM financial_periods
                ORDER BY start_date DESC, id DESC
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT *
                FROM financial_periods
                WHERE status = ?
                ORDER BY start_date DESC, id DESC
                """,
                (status,),
            ).fetchall()

        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_period_summary(period_id: int) -> dict | None:
    """Return the database summary view for one period."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT *
            FROM v_financial_period_summary
            WHERE period_id = ?
            """,
            (period_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


# ============================================================
# 6. EXACT INTEGER ALLOCATION CALCULATION
# ============================================================

def _calculer_allocations_exactes(
    balance: int,
    categories: list,
) -> list[dict]:
    """
    Allocate a positive integer CDF balance using basis points.

    Uses the largest-remainder method:
        1. Calculate each exact numerator: balance * basis points.
        2. Assign the integer floor of each share.
        3. Distribute remaining francs to the largest remainders.
        4. Break ties deterministically by category ID.

    Guarantees:
        - No fractional CDF francs.
        - No amount is lost or created.
        - Sum of allocations equals the exact balance.
    """
    if balance <= 0:
        raise ValueError("Le solde à ventiler doit être strictement positif.")

    if len(categories) != EXPECTED_ALLOCATION_COUNT:
        raise ValueError("Il faut exactement huit catégories actives.")

    total_basis_points = sum(
        int(category["percentage_basis_points"])
        for category in categories
    )

    if total_basis_points != EXPECTED_TOTAL_BASIS_POINTS:
        raise ValueError(
            "La configuration officielle des allocations doit totaliser 100%."
        )

    results = []
    allocated_total = 0

    for category in categories:
        numerator = balance * int(category["percentage_basis_points"])
        amount, remainder = divmod(numerator, EXPECTED_TOTAL_BASIS_POINTS)

        results.append(
            {
                "category_id": category["id"],
                "name": category["name"],
                "percentage_basis_points": category["percentage_basis_points"],
                "allocation_amount": amount,
                "remainder": remainder,
            }
        )
        allocated_total += amount

    remaining = balance - allocated_total

    # Largest fractional remainders receive the remaining whole francs.
    ranking = sorted(
        range(len(results)),
        key=lambda index: (
            -results[index]["remainder"],
            results[index]["category_id"],
        ),
    )

    for index in ranking[:remaining]:
        results[index]["allocation_amount"] += 1

    if sum(item["allocation_amount"] for item in results) != balance:
        raise ArithmeticError("Erreur interne : les allocations ne totalisent pas le solde.")

    return results


# ============================================================
# 7. CLOSE A FINANCIAL PERIOD
# ============================================================

def fermer_periode(period_id: int) -> dict:
    """
    Close an OPEN period using cumulative allocation (Option B).

    All operations run in one database transaction:
        1. Read the OPEN period and totals.
        2. Calculate Solde à Ventiler = entries - expenses.
        3. Read the eight official active categories.
        4. Calculate exact whole-franc allocations.
        5. Insert eight allocation records.
        6. Change status to CLOSED and set closed_at.
        7. Let schema triggers validate the closing.

    If any operation fails, every change is rolled back.
    A closed period cannot be reopened.
    """
    if isinstance(period_id, bool) or not isinstance(period_id, int) or period_id <= 0:
        raise ValueError("period_id doit être un identifiant entier positif.")

    with transaction() as conn:
        period = conn.execute(
            """
            SELECT *
            FROM financial_periods
            WHERE id = ?
            """,
            (period_id,),
        ).fetchone()

        if period is None:
            raise ValueError(f"Période {period_id} introuvable.")

        if period["status"] != "OPEN":
            raise ValueError(
                f"La période {period_id} est déjà {period['status']}."
            )

        if period["currency"] != DEFAULT_CURRENCY:
            raise ValueError("La clôture actuelle est limitée aux périodes CDF.")

        total_entries = int(period["total_entries"])
        total_expenses = int(period["total_expenses"])
        balance = total_entries - total_expenses

        if balance <= 0:
            raise ValueError(
                "Impossible de clôturer : le Solde à Ventiler doit être positif. "
                f"Solde actuel : {balance} CDF."
            )

        # Reconcile stored period totals with the actual transactions.
        actual_totals = conn.execute(
            """
            SELECT
                COALESCE(SUM(entry_amount), 0) AS total_entries,
                COALESCE(SUM(exit_amount), 0) AS total_expenses
            FROM transactions
            WHERE period_id = ?
            """,
            (period_id,),
        ).fetchone()

        if (
            int(actual_totals["total_entries"]) != total_entries
            or int(actual_totals["total_expenses"]) != total_expenses
        ):
            raise ValueError(
                "Les totaux de la période ne correspondent pas aux transactions."
            )

        categories = conn.execute(
            """
            SELECT id, name, percentage_basis_points
            FROM allocation_categories
            WHERE is_active = 1
            ORDER BY id ASC
            """
        ).fetchall()

        allocations = _calculer_allocations_exactes(balance, categories)

        for allocation in allocations:
            conn.execute(
                """
                INSERT INTO allocations
                    (
                        period_id,
                        category_id,
                        percentage_basis_points,
                        allocation_amount
                    )
                VALUES (?, ?, ?, ?)
                """,
                (
                    period_id,
                    allocation["category_id"],
                    allocation["percentage_basis_points"],
                    allocation["allocation_amount"],
                ),
            )

        closed_at = datetime.now().astimezone().isoformat(timespec="seconds")

        cursor = conn.execute(
            """
            UPDATE financial_periods
            SET status = 'CLOSED',
                closed_at = ?
            WHERE id = ?
              AND status = 'OPEN'
            """,
            (closed_at, period_id),
        )

        if cursor.rowcount != 1:
            raise RuntimeError("La période n'a pas pu être clôturée.")

    # Fetch the committed record using a fresh connection.
    closed_period = get_period(period_id)

    if closed_period is None:
        raise RuntimeError("La période clôturée est introuvable après validation.")

    return closed_period


# ============================================================
# 8. RETRIEVE ALLOCATIONS FOR A PERIOD
# ============================================================

def get_allocations(period_id: int) -> list[dict]:
    """Return the eight allocation records for a period."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                a.id,
                a.period_id,
                a.category_id,
                c.name AS category_name,
                a.percentage_basis_points,
                a.allocation_amount,
                a.created_at
            FROM allocations a
            INNER JOIN allocation_categories c
                ON c.id = a.category_id
            WHERE a.period_id = ?
            ORDER BY c.id ASC
            """,
            (period_id,),
        ).fetchall()

        return [dict(row) for row in rows]
    finally:
        conn.close()


# ============================================================
# END OF MALEKESA AGENT PERIOD MANAGEMENT MODULE
# ============================================================
