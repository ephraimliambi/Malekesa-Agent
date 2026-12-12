"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Database Test Suite

File:
    tests/test_database.py

Description:
    Automated testing of the SQLite database infrastructure.

Database:
    Rice Mill Financial Management System

Location:
    Malekesa, Democratic Republic of Congo

Testing Framework:
    Python unittest

Acceptance Criteria:
    1. Automatic database creation.
    2. Schema initialization.
    3. Three database tables.
    4. Eight allocation categories.
    5. Allocation percentages equal 100%.
    6. Foreign-key enforcement.
    7. WAL journal mode.
    8. Transaction commit.
    9. Transaction rollback.

============================================================
"""

import sqlite3
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from app.database import connection as database


# ============================================================
# 1. DATABASE TEST CONFIGURATION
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
    "transactions",
    "allocations",
}


# ============================================================
# 2. DATABASE TEST CLASS
# ============================================================

class TestDatabase(unittest.TestCase):

    """
    Test the MALEKESA AGENT database infrastructure.

    Each test uses an independent temporary database.

    The production database is never modified.
    """

    def setUp(self):

        """
        Prepare an isolated temporary database environment.
        """

        self.temp_directory = tempfile.TemporaryDirectory()

        self.test_directory = Path(
            self.temp_directory.name
        )

        self.test_database_directory = (
            self.test_directory / "data"
        )

        self.test_database_path = (
            self.test_database_directory / "test_malekesa.db"
        )

        # Preserve the original schema location
        self.schema_path = database.SCHEMA_PATH

        # Redirect database configuration to temporary storage
        self.database_patches = [
            patch.object(
                database,
                "DATABASE_DIR",
                self.test_database_directory
            ),

            patch.object(
                database,
                "DATABASE_PATH",
                self.test_database_path
            ),
        ]

        for database_patch in self.database_patches:
            database_patch.start()

    def tearDown(self):

        """
        Restore original configuration and remove temporary files.
        """

        for database_patch in reversed(self.database_patches):
            database_patch.stop()

        self.temp_directory.cleanup()

    # ========================================================
    # HELPER METHODS
    # ========================================================

    def initialize_test_database(self):

        """
        Initialize the isolated test database.
        """

        database.initialize_database()

        self.assertTrue(
            self.test_database_path.exists()
        )

    def get_test_connection(self):

        """
        Return a connection to the isolated test database.
        """

        return database.get_connection()

    # ========================================================
    # TEST 1: AUTOMATIC DATABASE CREATION
    # ========================================================

    def test_01_automatic_database_creation(self):

        """
        Verify that get_connection() automatically creates
        the database directory and SQLite database file.
        """

        self.assertFalse(
            self.test_database_path.exists()
        )

        connection = self.get_test_connection()

        try:

            self.assertTrue(
                self.test_database_directory.exists()
            )

            self.assertTrue(
                self.test_database_path.exists()
            )

            self.assertIsInstance(
                connection,
                sqlite3.Connection
            )

        finally:

            connection.close()

    # ========================================================
    # TEST 2: SCHEMA INITIALIZATION
    # ========================================================

    def test_02_schema_initialization(self):

        """
        Verify that initialize_database() successfully executes
        the database schema.
        """

        self.initialize_test_database()

        connection = self.get_test_connection()

        try:

            tables = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                AND name NOT LIKE 'sqlite_%'
                """
            ).fetchall()

            self.assertGreater(
                len(tables),
                0
            )

        finally:

            connection.close()

    # ========================================================
    # TEST 3: THREE DATABASE TABLES
    # ========================================================

    def test_03_three_database_tables(self):

        """
        Verify that the database contains exactly three
        application tables.
        """

        self.initialize_test_database()

        connection = self.get_test_connection()

        try:

            tables = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                AND name NOT LIKE 'sqlite_%'
                """
            ).fetchall()

            actual_tables = {
                row["name"] for row in tables
            }

            self.assertEqual(
                actual_tables,
                EXPECTED_TABLES
            )

        finally:

            connection.close()

    # ========================================================
    # TEST 4: EIGHT ALLOCATION CATEGORIES
    # ========================================================

    def test_04_eight_allocation_categories(self):

        """
        Verify that all eight official financial allocation
        categories are initialized correctly.
        """

        self.initialize_test_database()

        connection = self.get_test_connection()

        try:

            categories = connection.execute(
                """
                SELECT name, percentage_basis_points
                FROM allocation_categories
                WHERE is_active = 1
                """
            ).fetchall()

            actual_categories = {
                row["name"]: row["percentage_basis_points"]
                for row in categories
            }

            self.assertEqual(
                len(actual_categories),
                8
            )

            self.assertEqual(
                actual_categories,
                EXPECTED_CATEGORIES
            )

        finally:

            connection.close()

    # ========================================================
    # TEST 5: ALLOCATION PERCENTAGES = 100%
    # ========================================================

    def test_05_allocation_percentages_equal_100(self):

        """
        Verify that the eight allocation categories
        total exactly 10,000 basis points (100%).
        """

        self.initialize_test_database()

        connection = self.get_test_connection()

        try:

            total = connection.execute(
                """
                SELECT SUM(percentage_basis_points)
                FROM allocation_categories
                WHERE is_active = 1
                """
            ).fetchone()[0]

            self.assertEqual(
                total,
                10000
            )

        finally:

            connection.close()

    # ========================================================
    # TEST 6: FOREIGN KEY ENFORCEMENT
    # ========================================================

    def test_06_foreign_key_enforcement(self):

        """
        Verify that SQLite rejects allocations referencing
        nonexistent transactions or allocation categories.
        """

        self.initialize_test_database()

        connection = self.get_test_connection()

        try:

            foreign_keys = connection.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]

            self.assertEqual(
                foreign_keys,
                1
            )

            # Create a valid financial transaction

            connection.execute(
                """
                INSERT INTO transactions (
                    transaction_date,
                    transaction_type,
                    description,
                    entry_amount,
                    exit_amount,
                    balance_amount,
                    currency
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "2026-12-12",
                    "ENTREE",
                    "Test transaction",
                    100000,
                    0,
                    100000,
                    "CDF"
                )
            )

            transaction_id = connection.execute(
                "SELECT last_insert_rowid()"
            ).fetchone()[0]

            # Attempt allocation with nonexistent category

            with self.assertRaises(sqlite3.IntegrityError):

                connection.execute(
                    """
                    INSERT INTO allocations (
                        transaction_id,
                        category_id,
                        percentage_basis_points,
                        allocation_amount
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        transaction_id,
                        999999,
                        2000,
                        20000
                    )
                )

            # Attempt allocation with nonexistent transaction

            personnel_id = connection.execute(
                """
                SELECT id
                FROM allocation_categories
                WHERE name = 'Personnel'
                """
            ).fetchone()[0]

            with self.assertRaises(sqlite3.IntegrityError):

                connection.execute(
                    """
                    INSERT INTO allocations (
                        transaction_id,
                        category_id,
                        percentage_basis_points,
                        allocation_amount
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        999999,
                        personnel_id,
                        2000,
                        20000
                    )
                )

        finally:

            connection.close()

    # ========================================================
    # TEST 7: WAL JOURNAL MODE
    # ========================================================

    def test_07_wal_journal_mode(self):

        """
        Verify that SQLite WAL journal mode is enabled.
        """

        self.initialize_test_database()

        connection = self.get_test_connection()

        try:

            journal_mode = connection.execute(
                "PRAGMA journal_mode"
            ).fetchone()[0]

            self.assertEqual(
                journal_mode.lower(),
                "wal"
            )

        finally:

            connection.close()

    # ========================================================
    # TEST 8: TRANSACTION COMMIT
    # ========================================================

    def test_08_transaction_commit(self):

        """
        Verify that successful financial transactions
        are permanently committed.
        """

        self.initialize_test_database()

        with database.transaction() as connection:

            connection.execute(
                """
                INSERT INTO transactions (
                    transaction_date,
                    transaction_type,
                    description,
                    entry_amount,
                    exit_amount,
                    balance_amount,
                    currency
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "2026-12-12",
                    "ENTREE",
                    "Rice milling revenue",
                    500000,
                    0,
                    500000,
                    "CDF"
                )
            )

        # Verify persistence using a new connection

        connection = self.get_test_connection()

        try:

            result = connection.execute(
                """
                SELECT COUNT(*)
                FROM transactions
                WHERE description = ?
                """,
                ("Rice milling revenue",)
            ).fetchone()[0]

            self.assertEqual(
                result,
                1
            )

        finally:

            connection.close()

    # ========================================================
    # TEST 9: TRANSACTION ROLLBACK
    # ========================================================

    def test_09_transaction_rollback(self):

        """
        Verify that failed financial transactions
        are automatically rolled back.
        """

        self.initialize_test_database()

        with self.assertRaises(RuntimeError):

            with database.transaction() as connection:

                connection.execute(
                    """
                    INSERT INTO transactions (
                        transaction_date,
                        transaction_type,
                        description,
                        entry_amount,
                        exit_amount,
                        balance_amount,
                        currency
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "2026-12-12",
                        "ENTREE",
                        "Transaction to rollback",
                        250000,
                        0,
                        250000,
                        "CDF"
                    )
                )

                # Simulate an application failure

                raise RuntimeError(
                    "Simulated financial processing failure."
                )

        # Verify that the transaction was not saved

        connection = self.get_test_connection()

        try:

            result = connection.execute(
                """
                SELECT COUNT(*)
                FROM transactions
                WHERE description = ?
                """,
                ("Transaction to rollback",)
            ).fetchone()[0]

            self.assertEqual(
                result,
                0
            )

        finally:

            connection.close()


# ============================================================
# 3. TEST EXECUTION
# ============================================================

if __name__ == "__main__":

    unittest.main(verbosity=2)


# ============================================================
# END OF DATABASE TEST SUITE
# ============================================================