"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Financial Transaction Management

File:
    app/caisse/transactions.py

Description:
    Registration, validation, retrieval and calculation
    of financial transactions for the rice mill.

Accounting Rules:
    - Current currency: the configured currency only.
    - Currency amounts are whole minor units (INTEGER).
    - One transaction belongs to one financial period.
    - One period contains cumulative transactions.
    - ENTREE = Income.
    - SORTIE = Expense.
    - MIXTE = Income and expense.
    - Balance = Total Entries - Total Expenses.

Database:
    SQLite

============================================================
"""

import sqlite3

from datetime import date
from typing import Any

from app.config.settings import DEFAULT_CURRENCY
from app.database.connection import get_connection, transaction


# ============================================================
# 1. CONFIGURATION
# ============================================================


VALID_TRANSACTION_TYPES = {
    "ENTREE",
    "SORTIE",
    "MIXTE",
}


# ============================================================
# 2. VALIDATION HELPERS
# ============================================================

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


def _validate_transaction_id(transaction_id: int) -> int:
    """
    Validate a transaction identifier.
    """

    if (
        isinstance(transaction_id, bool)
        or not isinstance(transaction_id, int)
        or transaction_id <= 0
    ):
        raise ValueError(
            "transaction_id doit être un entier positif."
        )

    return transaction_id


def _validate_amount(amount: int, field_name: str) -> int:
    """
    Validate a financial amount.

    Only non-negative integers are accepted.

    Booleans, floats and strings are rejected.
    """

    if isinstance(amount, bool) or not isinstance(amount, int):
        raise ValueError(
            f"{field_name} doit être un nombre entier {DEFAULT_CURRENCY}."
        )

    if amount < 0:
        raise ValueError(
            f"{field_name} ne peut pas être négatif."
        )

    return amount


def _validate_iso_date(value: str) -> date:
    """
    Validate a date using strict YYYY-MM-DD format.
    """

    if not isinstance(value, str):
        raise ValueError(
            "La date doit respecter le format YYYY-MM-DD."
        )

    try:
        parsed_date = date.fromisoformat(value)

    except ValueError as exc:
        raise ValueError(
            f"Date invalide : {value!r}. "
            "Format attendu : YYYY-MM-DD."
        ) from exc

    if parsed_date.isoformat() != value:
        raise ValueError(
            "La date doit respecter exactement "
            "le format YYYY-MM-DD."
        )

    return parsed_date


def _validate_transaction_type(transaction_type: str) -> str:
    """
    Validate transaction type.
    """

    if (
        not isinstance(transaction_type, str)
        or transaction_type not in VALID_TRANSACTION_TYPES
    ):
        raise ValueError(
            "Type de transaction invalide. "
            "Valeurs autorisées : ENTREE, SORTIE, MIXTE."
        )

    return transaction_type


def _row_to_dict(row: Any) -> dict | None:
    """
    Convert SQLite row into a Python dictionary.
    """

    return dict(row) if row is not None else None


# ============================================================
# 3. REGISTER A FINANCIAL TRANSACTION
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
    Register a financial transaction.

    Supported transaction types:

        ENTREE:
            entry_amount > 0
            exit_amount = 0

        SORTIE:
            entry_amount = 0
            exit_amount > 0

        MIXTE:
            entry_amount > 0
            exit_amount > 0

    Returns:
        int: Newly created transaction ID.

    Raises:
        ValueError: Invalid financial information.
    """

    # --------------------------------------------------------
    # 1. Validate period ID
    # --------------------------------------------------------

    period_id = _validate_period_id(period_id)

    # --------------------------------------------------------
    # 2. Validate transaction date
    # --------------------------------------------------------

    parsed_date = _validate_iso_date(transaction_date)

    # --------------------------------------------------------
    # 3. Validate transaction type
    # --------------------------------------------------------

    transaction_type = _validate_transaction_type(
        transaction_type
    )

    # --------------------------------------------------------
    # 4. Validate description
    # --------------------------------------------------------

    if (
        not isinstance(description, str)
        or not description.strip()
    ):
        raise ValueError(
            "La description de la transaction est obligatoire."
        )

    description = description.strip()

    # --------------------------------------------------------
    # 5. Validate financial amounts
    # --------------------------------------------------------

    entry_amount = _validate_amount(
        entry_amount,
        "entry_amount",
    )

    exit_amount = _validate_amount(
        exit_amount,
        "exit_amount",
    )

    # --------------------------------------------------------
    # 6. Validate transaction consistency
    # --------------------------------------------------------

    if transaction_type == "ENTREE":

        if entry_amount <= 0 or exit_amount != 0:
            raise ValueError(
                "Une transaction ENTREE doit avoir "
                "une entrée positive et une sortie égale à zéro."
            )

    elif transaction_type == "SORTIE":

        if exit_amount <= 0 or entry_amount != 0:
            raise ValueError(
                "Une transaction SORTIE doit avoir "
                "une sortie positive et une entrée égale à zéro."
            )

    elif transaction_type == "MIXTE":

        if entry_amount <= 0 or exit_amount <= 0:
            raise ValueError(
                "Une transaction MIXTE doit avoir "
                "une entrée et une sortie positives."
            )

    # --------------------------------------------------------
    # 7. Validate currency
    # --------------------------------------------------------

    if currency != DEFAULT_CURRENCY:
        raise ValueError(
            "La devise actuellement autorisée "
            f"est {DEFAULT_CURRENCY}."
        )

    # --------------------------------------------------------
    # 8. Validate optional fields
    # --------------------------------------------------------

    if reference is not None:
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError(
                "La référence doit être une chaîne non vide."
            )

        reference = reference.strip()

    if recorded_by is not None:
        if not isinstance(recorded_by, str) or not recorded_by.strip():
            raise ValueError(
                "recorded_by doit être une chaîne non vide."
            )

        recorded_by = recorded_by.strip()

    if notes is not None and not isinstance(notes, str):
        raise ValueError(
            "notes doit être une chaîne de caractères."
        )

    # --------------------------------------------------------
    # 9. Database operation
    # --------------------------------------------------------

    try:

        with transaction() as conn:

            # Verify that the financial period exists.

            period = conn.execute(
                """
                SELECT
                    id,
                    start_date,
                    end_date,
                    status,
                    currency

                FROM financial_periods

                WHERE id = ?
                """,
                (period_id,),
            ).fetchone()

            if period is None:
                raise ValueError(
                    f"La période financière {period_id} "
                    "n'existe pas."
                )

            # Verify that the period is OPEN.

            if period["status"] != "OPEN":
                raise ValueError(
                    "Impossible d'ajouter une transaction "
                    "dans une période clôturée."
                )

            # Verify that the transaction date belongs
            # to the selected financial period.

            if not (
                period["start_date"]
                <= parsed_date.isoformat()
                <= period["end_date"]
            ):
                raise ValueError(
                    "La date de transaction est "
                    "en dehors de la période financière."
                )

            # Verify period currency.

            if period["currency"] != DEFAULT_CURRENCY:
                raise ValueError(
                    f"La période doit utiliser la devise {DEFAULT_CURRENCY}."
                )

            # Insert transaction.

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
                    parsed_date.isoformat(),
                    transaction_type,
                    description,
                    entry_amount,
                    exit_amount,
                    DEFAULT_CURRENCY,
                    reference,
                    recorded_by,
                    notes,
                ),
            )

            transaction_id = cursor.lastrowid

            return transaction_id

    except sqlite3.IntegrityError as exc:

        raise ValueError(
            f"Impossible d'enregistrer la transaction : {exc}"
        ) from exc


# ============================================================
# 4. RETRIEVE TRANSACTION BY ID
# ============================================================

def get_transaction(transaction_id: int) -> dict | None:
    """
    Retrieve one transaction by its ID.

    Returns:
        dict: Transaction information.
        None: Transaction does not exist.
    """

    transaction_id = _validate_transaction_id(
        transaction_id
    )

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT *
            FROM transactions
            WHERE id = ?
            """,
            (transaction_id,),
        ).fetchone()

        return _row_to_dict(row)

    finally:
        conn.close()


# ============================================================
# 5. LIST TRANSACTIONS BY FINANCIAL PERIOD
# ============================================================

def lister_transactions(period_id: int) -> list[dict]:
    """
    Retrieve all transactions belonging to a period.

    Transactions are ordered chronologically.

    Returns:
        list[dict]: Transactions.
    """

    period_id = _validate_period_id(period_id)

    conn = get_connection()

    try:

        # Verify period existence.

        period = conn.execute(
            """
            SELECT id
            FROM financial_periods
            WHERE id = ?
            """,
            (period_id,),
        ).fetchone()

        if period is None:
            raise ValueError(
                f"La période financière {period_id} "
                "n'existe pas."
            )

        rows = conn.execute(
            """
            SELECT *
            FROM transactions

            WHERE period_id = ?

            ORDER BY
                transaction_date ASC,
                id ASC
            """,
            (period_id,),
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]

    finally:
        conn.close()


# ============================================================
# 6. CALCULATE FINANCIAL PERIOD TOTALS
# ============================================================

def get_period_totals(period_id: int) -> dict | None:
    """
    Calculate cumulative financial totals for one period.

    Financial calculations:

        Total Entries = SUM(entry_amount)

        Total Expenses = SUM(exit_amount)

        Balance = Entries - Expenses

    Returns:
        dict:
            total_entries
            total_expenses
            balance_amount

        None:
            Period does not exist.
    """

    period_id = _validate_period_id(period_id)

    conn = get_connection()

    try:

        period = conn.execute(
            """
            SELECT
                total_entries,
                total_expenses,
                balance_amount

            FROM financial_periods

            WHERE id = ?
            """,
            (period_id,),
        ).fetchone()

        if period is None:
            return None

        return {
            "total_entries": int(period["total_entries"]),
            "total_expenses": int(period["total_expenses"]),
            "balance_amount": int(period["balance_amount"]),
        }

    finally:
        conn.close()


# ============================================================
# 7. CALCULATE SOLDE À VENTILER
# ============================================================

def calculer_solde_a_ventiler(period_id: int) -> int:
    """
    Calculate the cumulative balance available for allocation.

    Formula:

        Solde à Ventiler =
        Total Entries - Total Expenses

    A negative balance is permitted here.

    Allocation closing is handled separately by periods.py.
    """

    period_id = _validate_period_id(period_id)

    totals = get_period_totals(period_id)

    if totals is None:
        raise ValueError(
            f"La période financière {period_id} "
            "n'existe pas."
        )

    return (
        totals["total_entries"]
        - totals["total_expenses"]
    )


# ============================================================
# 8. DETERMINE FINANCIAL RESULT
# ============================================================

def get_period_result(period_id: int) -> dict:
    """
    Determine the financial result of a period.

    Results:

        BENEFICE:
            Balance > 0

        EQUILIBRE:
            Balance = 0

        PERTE:
            Balance < 0

    Returns:
        dict:
            total_entries
            total_expenses
            balance_amount
            financial_result
    """

    period_id = _validate_period_id(period_id)

    totals = get_period_totals(period_id)

    if totals is None:
        raise ValueError(
            f"La période financière {period_id} "
            "n'existe pas."
        )

    balance = totals["balance_amount"]

    if balance > 0:
        financial_result = "BENEFICE"

    elif balance == 0:
        financial_result = "EQUILIBRE"

    else:
        financial_result = "PERTE"

    return {
        "total_entries": totals["total_entries"],
        "total_expenses": totals["total_expenses"],
        "balance_amount": balance,
        "financial_result": financial_result,
    }


# ============================================================
# END OF MALEKESA AGENT TRANSACTION MANAGEMENT
# ============================================================
