"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Database Test Suite

File:
    tests/test_database.py

Description:
    Integration tests for the SQLite financial database.

Testing:
    Python unittest

The tests use an isolated temporary database. The production
database is never modified.

Run from the project root:
    python -m unittest tests.test_database -v

============================================================
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.database import connection as database


# ============================================================
# 1. EXPECTED DATABASE CONFIGURATION
# ============================================================

EXPECTED_CATEGORIES = {
    "Personnel": 2000,
    "Carburant et Lubrifiant": 2700,
    "Entretien et Réparation": 500,
    "Pièces de Rechange": 800,
    "Gestion et Administration": 1000,
    "Contributions et Taxes": 500,
    "Amortissement": 1500,
    "Rétribution du Capital": 1000,
}

EXPECTED_TABLES = {
    "allocation_categories",
    "financial_periods",
    "transactions",
    "allocations",
}

EXPECTED_VIEWS = {
    "v_allocation_configuration",
    "v_financial_period_summary",
}

EXPECTED_ALLOCATION_AMOUNTS = {
    "Personnel": 20000,
    "Carburant et Lubrifiant": 27000,
    "Entretien et Réparation": 5000,
    "Pièces de Rechange": 8000,
    "Gestion et Administration": 10000,
    "Contributions et Taxes": 5000,
    "Amortissement": 15000,
    "Rétribution du Capital": 10000,
}


# ============================================================
# 2. DATABASE TEST CLASS
# ============================================================

class TestDatabase(unittest.TestCase):
    """Integration tests for the MALEKESA AGENT database."""

    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.test_directory = Path(self.temp_directory.name)
        self.test_database_directory = self.test_directory / "data"
        self.test_database_path = (
            self.test_database_directory / "test_malekesa.db"
        )

        self.database_patches = [
            patch.object(
                database,
                "DATABASE_DIR",
                self.test_database_directory,
            ),
            patch.object(
                database,
                "DATABASE_PATH",
                self.test_database_path,
            ),
        ]

        for database_patch in self.database_patches:
            database_patch.start()

    def tearDown(self):
        for database_patch in reversed(self.database_patches):
            database_patch.stop()
        self.temp_directory.cleanup()

    # --------------------------------------------------------
    # Helpers
    # --------------------------------------------------------

    def initialize_test_database(self):
        database.initialize_database()
        self.assertTrue(self.test_database_path.exists())

    def get_test_connection(self):
        return database.get_connection()

    def create_period(
        self,
        connection,
        name="Semaine de test",
        start_date="2026-12-07",
        end_date="2026-12-13",
        currency="CDF",
    ):
        cursor = connection.execute(
            """
            INSERT INTO financial_periods (
                period_name,
                start_date,
                end_date,
                currency
            )
            VALUES (?, ?, ?, ?)
            """,
            (name, start_date, end_date, currency),
        )
        return cursor.lastrowid

    def create_transaction(
        self,
        connection,
        period_id,
        description="Recette du moulin",
        transaction_date="2026-12-10",
        transaction_type="ENTREE",
        entry_amount=100000,
        exit_amount=0,
        currency="CDF",
    ):
        cursor = connection.execute(
            """
            INSERT INTO transactions (
                period_id,
                transaction_date,
                transaction_type,
                description,
                entry_amount,
                exit_amount,
                currency
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                period_id,
                transaction_date,
                transaction_type,
                description,
                entry_amount,
                exit_amount,
                currency,
            ),
        )
        return cursor.lastrowid

    def create_all_allocations(self, connection, period_id):
        category_rows = connection.execute(
            """
            SELECT id, name, percentage_basis_points
            FROM allocation_categories
            WHERE is_active = 1
            ORDER BY id
            """
        ).fetchall()

        for row in category_rows:
            connection.execute(
                """
                INSERT INTO allocations (
                    period_id,
                    category_id,
                    percentage_basis_points,
                    allocation_amount
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    period_id,
                    row["id"],
                    row["percentage_basis_points"],
                    EXPECTED_ALLOCATION_AMOUNTS[row["name"]],
                ),
            )

    # ========================================================
    # TEST 1: AUTOMATIC DATABASE CREATION
    # ========================================================

    def test_01_automatic_database_creation(self):
        self.assertFalse(self.test_database_directory.exists())
        connection = self.get_test_connection()
        try:
            self.assertTrue(self.test_database_directory.exists())
            self.assertTrue(self.test_database_path.exists())
            self.assertIsInstance(connection, sqlite3.Connection)
        finally:
            connection.close()

    # ========================================================
    # TEST 2: SCHEMA INITIALIZATION
    # ========================================================

    def test_02_schema_initialization(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            objects = connection.execute(
                """
                SELECT type, name
                FROM sqlite_master
                WHERE type IN ('table', 'view')
                  AND name NOT LIKE 'sqlite_%'
                """
            ).fetchall()

            tables = {row["name"] for row in objects if row["type"] == "table"}
            views = {row["name"] for row in objects if row["type"] == "view"}

            self.assertEqual(tables, EXPECTED_TABLES)
            self.assertEqual(views, EXPECTED_VIEWS)
        finally:
            connection.close()

    # ========================================================
    # TEST 3: FOUR DATABASE TABLES
    # ========================================================

    def test_03_four_database_tables(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            rows = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name NOT LIKE 'sqlite_%'
                """
            ).fetchall()
            self.assertEqual({row["name"] for row in rows}, EXPECTED_TABLES)
        finally:
            connection.close()

    # ========================================================
    # TEST 4: EIGHT OFFICIAL ALLOCATION CATEGORIES
    # ========================================================

    def test_04_eight_allocation_categories(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            rows = connection.execute(
                """
                SELECT name, percentage_basis_points
                FROM allocation_categories
                WHERE is_active = 1
                """
            ).fetchall()
            actual = {
                row["name"]: row["percentage_basis_points"]
                for row in rows
            }
            self.assertEqual(len(actual), 8)
            self.assertEqual(actual, EXPECTED_CATEGORIES)
        finally:
            connection.close()

    # ========================================================
    # TEST 5: ALLOCATION PERCENTAGES EQUAL 100%
    # ========================================================

    def test_05_allocation_percentages_equal_100(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            total = connection.execute(
                """
                SELECT COALESCE(SUM(percentage_basis_points), 0)
                FROM allocation_categories
                WHERE is_active = 1
                """
            ).fetchone()[0]
            self.assertEqual(total, 10000)
        finally:
            connection.close()

    # ========================================================
    # TEST 6: FOREIGN KEY ENFORCEMENT
    # ========================================================

    def test_06_foreign_key_enforcement(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            enabled = connection.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]
            self.assertEqual(enabled, 1)

            period_id = self.create_period(connection)

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO transactions (
                        period_id, transaction_date, transaction_type,
                        description, entry_amount, exit_amount, currency
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        999999, "2026-12-10", "ENTREE",
                        "Période inexistante", 1000, 0, "CDF",
                    ),
                )

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO allocations (
                        period_id, category_id,
                        percentage_basis_points, allocation_amount
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (period_id, 999999, 2000, 2000),
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 7: WAL JOURNAL MODE
    # ========================================================

    def test_07_wal_journal_mode(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            mode = connection.execute(
                "PRAGMA journal_mode"
            ).fetchone()[0]
            self.assertEqual(mode.lower(), "wal")
        finally:
            connection.close()

    # ========================================================
    # TEST 8: TRANSACTION COMMIT
    # ========================================================

    def test_08_transaction_commit(self):
        self.initialize_test_database()
        with database.transaction() as connection:
            period_id = self.create_period(connection)
            self.create_transaction(connection, period_id)

        connection = self.get_test_connection()
        try:
            row = connection.execute(
                """
                SELECT total_entries, total_expenses, balance_amount
                FROM financial_periods
                WHERE period_name = ?
                """,
                ("Semaine de test",),
            ).fetchone()
            self.assertEqual(tuple(row), (100000, 0, 100000))
        finally:
            connection.close()

    # ========================================================
    # TEST 9: TRANSACTION ROLLBACK
    # ========================================================

    def test_09_transaction_rollback(self):
        self.initialize_test_database()
        with self.assertRaises(RuntimeError):
            with database.transaction() as connection:
                period_id = self.create_period(connection)
                self.create_transaction(
                    connection,
                    period_id,
                    description="Transaction à annuler",
                )
                raise RuntimeError("Échec simulé.")

        connection = self.get_test_connection()
        try:
            count = connection.execute(
                "SELECT COUNT(*) FROM financial_periods"
            ).fetchone()[0]
            self.assertEqual(count, 0)
        finally:
            connection.close()

    # ========================================================
    # TEST 10: WEEKLY PERIOD MUST CONTAIN SEVEN DAYS
    # ========================================================

    def test_10_period_must_contain_seven_days(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                self.create_period(
                    connection,
                    start_date="2026-12-07",
                    end_date="2026-12-12",
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 11: PERIODS MUST NOT OVERLAP
    # ========================================================

    def test_11_periods_must_not_overlap(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            self.create_period(connection)
            with self.assertRaises(sqlite3.IntegrityError):
                self.create_period(
                    connection,
                    name="Semaine chevauchante",
                    start_date="2026-12-10",
                    end_date="2026-12-16",
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 12: TRANSACTION MUST BE INSIDE ITS PERIOD
    # ========================================================

    def test_12_transaction_date_must_be_inside_period(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            with self.assertRaises(sqlite3.IntegrityError):
                self.create_transaction(
                    connection,
                    period_id,
                    transaction_date="2026-12-20",
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 13: TRANSACTION CURRENCY MUST MATCH PERIOD
    # ========================================================

    def test_13_transaction_currency_must_match_period(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection, currency="CDF")
            with self.assertRaises(sqlite3.IntegrityError):
                self.create_transaction(
                    connection,
                    period_id,
                    currency="USD",
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 14: FINANCIAL TOTALS UPDATE AUTOMATICALLY
    # ========================================================

    def test_14_financial_totals_update_automatically(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            self.create_transaction(
                connection,
                period_id,
                description="Recette",
                entry_amount=500000,
                exit_amount=0,
            )
            self.create_transaction(
                connection,
                period_id,
                description="Dépense carburant",
                transaction_type="SORTIE",
                entry_amount=0,
                exit_amount=150000,
            )

            row = connection.execute(
                """
                SELECT total_entries, total_expenses, balance_amount
                FROM financial_periods
                WHERE id = ?
                """,
                (period_id,),
            ).fetchone()
            self.assertEqual(tuple(row), (500000, 150000, 350000))
        finally:
            connection.close()

    # ========================================================
    # TEST 15: GENERATED TRANSACTION BALANCE
    # ========================================================

    def test_15_transaction_balance_is_generated(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            transaction_id = self.create_transaction(
                connection,
                period_id,
                transaction_type="MIXTE",
                entry_amount=100000,
                exit_amount=25000,
            )
            balance = connection.execute(
                "SELECT balance_amount FROM transactions WHERE id = ?",
                (transaction_id,),
            ).fetchone()[0]
            self.assertEqual(balance, 75000)
        finally:
            connection.close()

    # ========================================================
    # TEST 16: ALLOCATION CATEGORY CAN ONLY BE USED ONCE
    # ========================================================

    def test_16_duplicate_period_category_allocation_is_rejected(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            category = connection.execute(
                """
                SELECT id, percentage_basis_points
                FROM allocation_categories
                WHERE name = 'Personnel'
                """
            ).fetchone()

            values = (
                period_id,
                category["id"],
                category["percentage_basis_points"],
                20000,
            )
            statement = """
                INSERT INTO allocations (
                    period_id, category_id,
                    percentage_basis_points, allocation_amount
                )
                VALUES (?, ?, ?, ?)
            """
            connection.execute(statement, values)
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(statement, values)
        finally:
            connection.close()

    # ========================================================
    # TEST 17: ALLOCATION MUST MATCH OFFICIAL PERCENTAGE
    # ========================================================

    def test_17_invalid_allocation_percentage_is_rejected(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            personnel_id = connection.execute(
                "SELECT id FROM allocation_categories WHERE name = 'Personnel'"
            ).fetchone()[0]

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO allocations (
                        period_id, category_id,
                        percentage_basis_points, allocation_amount
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (period_id, personnel_id, 1500, 15000),
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 18: VALID FINANCIAL CLOSING
    # ========================================================

    def test_18_valid_financial_closing(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            self.create_transaction(connection, period_id)
            self.create_all_allocations(connection, period_id)

            connection.execute(
                """
                UPDATE financial_periods
                SET status = 'CLOSED',
                    closed_at = '2026-12-13 18:00:00'
                WHERE id = ?
                """,
                (period_id,),
            )

            row = connection.execute(
                "SELECT status, closed_at FROM financial_periods WHERE id = ?",
                (period_id,),
            ).fetchone()
            self.assertEqual(row["status"], "CLOSED")
            self.assertIsNotNone(row["closed_at"])
        finally:
            connection.close()

    # ========================================================
    # TEST 19: CLOSING WITHOUT ALL ALLOCATIONS IS REJECTED
    # ========================================================

    def test_19_closing_without_eight_allocations_is_rejected(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            self.create_transaction(connection, period_id)

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    UPDATE financial_periods
                    SET status = 'CLOSED',
                        closed_at = '2026-12-13 18:00:00'
                    WHERE id = ?
                    """,
                    (period_id,),
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 20: CLOSED PERIOD CANNOT BE REOPENED
    # ========================================================

    def test_20_closed_period_cannot_be_reopened(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            self.create_transaction(connection, period_id)
            self.create_all_allocations(connection, period_id)

            connection.execute(
                """
                UPDATE financial_periods
                SET status = 'CLOSED',
                    closed_at = '2026-12-13 18:00:00'
                WHERE id = ?
                """,
                (period_id,),
            )

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    UPDATE financial_periods
                    SET status = 'OPEN', closed_at = NULL
                    WHERE id = ?
                    """,
                    (period_id,),
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 21: CLOSED PERIOD CANNOT RECEIVE TRANSACTIONS
    # ========================================================

    def test_21_closed_period_rejects_new_transactions(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            self.create_transaction(connection, period_id)
            self.create_all_allocations(connection, period_id)
            connection.execute(
                """
                UPDATE financial_periods
                SET status = 'CLOSED',
                    closed_at = '2026-12-13 18:00:00'
                WHERE id = ?
                """,
                (period_id,),
            )

            with self.assertRaises(sqlite3.IntegrityError):
                self.create_transaction(
                    connection,
                    period_id,
                    description="Transaction après clôture",
                )
        finally:
            connection.close()

    # ========================================================
    # TEST 22: ALLOCATION CONFIGURATION VIEW
    # ========================================================

    def test_22_allocation_configuration_view(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            row = connection.execute(
                "SELECT * FROM v_allocation_configuration"
            ).fetchone()
            self.assertEqual(row["active_categories"], 8)
            self.assertEqual(row["total_basis_points"], 10000)
            self.assertEqual(row["configuration_valid"], 1)
        finally:
            connection.close()

    # ========================================================
    # TEST 23: FINANCIAL PERIOD SUMMARY VIEW
    # ========================================================

    def test_23_financial_period_summary_view(self):
        self.initialize_test_database()
        connection = self.get_test_connection()
        try:
            period_id = self.create_period(connection)
            self.create_transaction(connection, period_id)
            row = connection.execute(
                """
                SELECT transaction_count, allocation_count, balance_amount
                FROM v_financial_period_summary
                WHERE period_id = ?
                """,
                (period_id,),
            ).fetchone()
            self.assertEqual(row["transaction_count"], 1)
            self.assertEqual(row["allocation_count"], 0)
            self.assertEqual(row["balance_amount"], 100000)
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
