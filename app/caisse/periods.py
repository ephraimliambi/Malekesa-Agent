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
    - One period = configured official allocations.
    - Allocation base = total entries - total expenses.
    - Current operating currency = the configured currency only.
    - Currency amounts are stored as whole minor units (INTEGER).

Responsibilities:
    - Open weekly financial periods.
    - Retrieve financial periods.
    - Retrieve period history and summaries.
    - Calculate and record the configured cumulative allocations.
    - Close a financial period atomically.

Transaction registration and retrieval are handled by:
    app/caisse/transactions.py

The database schema remains the final authority for constraints.
All write operations use the transaction() context manager.

============================================================
"""

from datetime import date, datetime
from typing import Any

from app.config.settings import DEFAULT_CURRENCY, EXPECTED_ALLOCATION_COUNT
from app.database.connection import get_connection, transaction


# ============================================================
# 1. CONFIGURATION
# ============================================================


EXPECTED_TOTAL_BASIS_POINTS = 10_000


# ============================================================
# 2. INPUT VALIDATION HELPERS
# ============================================================

def _validate_iso_date(value: str, field_name: str) -> date:
    """
    Validate a date in strict YYYY-MM-DD format.
    """

    if not isinstance(value, str):
        raise ValueError(
            f"{field_name} doit être une date YYYY-MM-DD."
        )

    try:
        parsed = date.fromisoformat(value)

    except ValueError as exc:
        raise ValueError(
            f"{field_name} invalide : {value!r}. "
            "Format attendu : YYYY-MM-DD."
        ) from exc

    if parsed.isoformat() != value:
        raise ValueError(
            f"{field_name} doit respecter exactement "
            "le format YYYY-MM-DD."
        )

    return parsed


def _validate_period_id(period_id: int) -> int:
    """
    Validate a financial period identifier.
    """

    if (
        isinstance(period_id, bool)
        or not isinstance(period_id, int)
        or period_id <= 0
    ):
        raise ValueError(
            "period_id doit être un identifiant entier positif."
        )

    return period_id


def _row_to_dict(row):
    """
    Convert sqlite3.Row to a regular dictionary.
    """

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

    The schema enforces:
        - Period-name uniqueness.
        - Seven-day duration.
        - Valid dates.
        - No overlapping periods.

    The current application workflow accepts the configured currency only.

    Returns:
        int: ID of the newly created financial period.
    """

    if not isinstance(period_name, str) or not period_name.strip():
        raise ValueError(
            "Le nom de la période est obligatoire."
        )

    start = _validate_iso_date(start_date, "start_date")
    end = _validate_iso_date(end_date, "end_date")

    if (end - start).days != 6:
        raise ValueError(
            "Une période financière doit contenir exactement 7 jours."
        )

    if currency != DEFAULT_CURRENCY:
        raise ValueError(
            "La devise actuellement autorisée "
            f"est {DEFAULT_CURRENCY}."
        )

    with transaction() as conn:

        cursor = conn.execute(
            """
            INSERT INTO financial_periods
                (
                    period_name,
                    start_date,
                    end_date,
                    currency,
                    status
                )
            VALUES (?, ?, ?, ?, 'OPEN')
            """,
            (
                period_name.strip(),
                start.isoformat(),
                end.isoformat(),
                DEFAULT_CURRENCY,
            ),
        )

        return cursor.lastrowid


# ============================================================
# 4. RETRIEVE ONE FINANCIAL PERIOD
# ============================================================

def get_period(period_id: int) -> dict | None:
    """
    Retrieve one financial period by ID.

    Returns:
        dict: Financial period information.
        None: If the period does not exist.
    """

    _validate_period_id(period_id)

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT *
            FROM financial_periods
            WHERE id = ?
            """,
            (period_id,),
        ).fetchone()

        return _row_to_dict(row)

    finally:
        conn.close()


# ============================================================
# 5. RETRIEVE THE CURRENT OPEN PERIOD
# ============================================================

def get_open_period() -> dict | None:
    """
    Retrieve the earliest-starting OPEN financial period.

    Returns:
        dict: Open financial period.
        None: If no open period exists.

    The database schema permits multiple non-overlapping
    OPEN periods.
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


# ============================================================
# 6. LIST FINANCIAL PERIODS
# ============================================================

def lister_periodes(
    status: str | None = None,
) -> list[dict]:
    """
    Retrieve financial periods ordered from newest to oldest.

    Parameters:
        status:
            OPEN   -> Open periods only.
            CLOSED -> Closed periods only.
            None   -> All periods.

    Returns:
        list[dict]: Financial periods.
    """

    if status is not None and status not in {"OPEN", "CLOSED"}:
        raise ValueError(
            "status doit être OPEN, CLOSED ou None."
        )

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


# ============================================================
# 7. RETRIEVE FINANCIAL PERIOD SUMMARY
# ============================================================

def get_period_summary(period_id: int) -> dict | None:
    """
    Retrieve the financial summary of one period.

    Uses:
        v_financial_period_summary

    The database view provides the stored period totals
    and summary information.

    Returns:
        dict: Period summary.
        None: If the period does not exist.
    """

    _validate_period_id(period_id)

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
# 8. EXACT INTEGER ALLOCATION CALCULATION
# ============================================================

def _calculer_allocations_exactes(
    balance: int,
    categories: list,
) -> list[dict]:
    """
    Allocate a positive integer balance using basis points.

    Uses the largest-remainder method.

    Steps:
        1. Calculate each exact numerator:
               balance * percentage_basis_points

        2. Assign the integer floor of each share.

        3. Distribute remaining francs to the largest remainders.

        4. Break ties deterministically by category ID.

    Guarantees:
        - No fractional units.
        - No amount is lost.
        - No amount is created.
        - Total allocations equal the exact balance.
    """

    if isinstance(balance, bool) or not isinstance(balance, int):
        raise ValueError(
            f"Le solde doit être un nombre entier en {DEFAULT_CURRENCY}."
        )

    if balance <= 0:
        raise ValueError(
            "Le solde à ventiler doit être strictement positif."
        )

    if len(categories) != EXPECTED_ALLOCATION_COUNT:
        raise ValueError(
            f"Il faut exactement {EXPECTED_ALLOCATION_COUNT} catégories actives."
        )

    total_basis_points = sum(
        int(category["percentage_basis_points"])
        for category in categories
    )

    if total_basis_points != EXPECTED_TOTAL_BASIS_POINTS:
        raise ValueError(
            "La configuration officielle des allocations "
            "doit totaliser 100%."
        )

    results = []

    allocated_total = 0

    for category in categories:

        numerator = (
            balance
            * int(category["percentage_basis_points"])
        )

        amount, remainder = divmod(
            numerator,
            EXPECTED_TOTAL_BASIS_POINTS,
        )

        results.append(
            {
                "category_id": category["id"],
                "name": category["name"],
                "percentage_basis_points": (
                    category["percentage_basis_points"]
                ),
                "allocation_amount": amount,
                "remainder": remainder,
            }
        )

        allocated_total += amount

    remaining = balance - allocated_total

    # Largest fractional remainders receive the remaining francs.

    ranking = sorted(
        range(len(results)),
        key=lambda index: (
            -results[index]["remainder"],
            results[index]["category_id"],
        ),
    )

    for index in ranking[:remaining]:

        results[index]["allocation_amount"] += 1

    # Final integrity check.

    calculated_total = sum(
        item["allocation_amount"]
        for item in results
    )

    if calculated_total != balance:
        raise ArithmeticError(
            "Erreur interne : les allocations "
            "ne totalisent pas le solde."
        )

    return results


# ============================================================
# 9. CLOSE A FINANCIAL PERIOD
# ============================================================

def fermer_periode(period_id: int) -> dict:
    """
    Close an OPEN financial period using cumulative allocation.

    Option B: Cumulative Allocation.

    Process:

        1. Retrieve the OPEN financial period.
        2. Read its cumulative entries and expenses.
        3. Calculate Solde à Ventiler.
        4. Reconcile stored totals with actual transactions.
        5. Retrieve the configured official active categories.
        6. Calculate exact whole-franc allocations.
        7. Insert the configured allocation records.
        8. Change the period status to CLOSED.
        9. Set closed_at.
       10. Let database triggers validate the closing.

    All operations run inside one database transaction.

    If any operation fails, every change is rolled back.

    A closed period cannot be reopened.

    Returns:
        dict: The closed financial period.
    """

    _validate_period_id(period_id)

    with transaction() as conn:

        # ----------------------------------------------------
        # 1. Retrieve financial period
        # ----------------------------------------------------

        period = conn.execute(
            """
            SELECT *
            FROM financial_periods
            WHERE id = ?
            """,
            (period_id,),
        ).fetchone()

        if period is None:
            raise ValueError(
                f"Période {period_id} introuvable."
            )

        if period["status"] != "OPEN":
            raise ValueError(
                f"La période {period_id} "
                f"est déjà {period['status']}."
            )

        if period["currency"] != DEFAULT_CURRENCY:
            raise ValueError(
                f"La clôture actuelle est limitée aux périodes {DEFAULT_CURRENCY}."
            )

        # ----------------------------------------------------
        # 2. Retrieve cumulative totals
        # ----------------------------------------------------

        total_entries = int(period["total_entries"])
        total_expenses = int(period["total_expenses"])

        # ----------------------------------------------------
        # 3. Calculate Solde à Ventiler
        # ----------------------------------------------------

        balance = total_entries - total_expenses

        if balance <= 0:
            raise ValueError(
                "Impossible de clôturer : "
                "le Solde à Ventiler doit être positif. "
                f"Solde actuel : {balance} {DEFAULT_CURRENCY}."
            )

        # ----------------------------------------------------
        # 4. Reconcile totals with actual transactions
        # ----------------------------------------------------

        actual_totals = conn.execute(
            """
            SELECT
                COALESCE(SUM(entry_amount), 0)
                    AS total_entries,

                COALESCE(SUM(exit_amount), 0)
                    AS total_expenses

            FROM transactions
            WHERE period_id = ?
            """,
            (period_id,),
        ).fetchone()

        actual_entries = int(
            actual_totals["total_entries"]
        )

        actual_expenses = int(
            actual_totals["total_expenses"]
        )

        if (
            actual_entries != total_entries
            or actual_expenses != total_expenses
        ):
            raise ValueError(
                "Les totaux de la période "
                "ne correspondent pas aux transactions."
            )

        # ----------------------------------------------------
        # 5. Retrieve official allocation categories
        # ----------------------------------------------------

        categories = conn.execute(
            """
            SELECT
                id,
                name,
                percentage_basis_points

            FROM allocation_categories

            WHERE is_active = 1

            ORDER BY id ASC
            """
        ).fetchall()

        # ----------------------------------------------------
        # 6. Calculate exact allocations
        # ----------------------------------------------------

        allocations = _calculer_allocations_exactes(
            balance,
            categories,
        )

        # ----------------------------------------------------
        # 7. Insert configured allocation records
        # ----------------------------------------------------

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

        # ----------------------------------------------------
        # 8. Close financial period
        # ----------------------------------------------------

        closed_at = (
            datetime.now()
            .astimezone()
            .isoformat(timespec="seconds")
        )

        cursor = conn.execute(
            """
            UPDATE financial_periods

            SET
                status = 'CLOSED',
                closed_at = ?

            WHERE
                id = ?
                AND status = 'OPEN'
            """,
            (
                closed_at,
                period_id,
            ),
        )

        if cursor.rowcount != 1:
            raise RuntimeError(
                "La période n'a pas pu être clôturée."
            )

    # --------------------------------------------------------
    # 9. Retrieve committed financial period
    # --------------------------------------------------------

    closed_period = get_period(period_id)

    if closed_period is None:
        raise RuntimeError(
            "La période clôturée est introuvable "
            "après validation."
        )

    return closed_period


# ============================================================
# 10. RETRIEVE ALLOCATIONS FOR A PERIOD
# ============================================================

def get_allocations(period_id: int) -> list[dict]:
    """
    Retrieve allocation records for one financial period.

    Returns:
        list[dict]: Allocation records ordered by category ID.
    """

    _validate_period_id(period_id)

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
