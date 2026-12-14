
"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Financial Period Management Test Suite

File:
    tests/test_periods.py

Description:
    Integration tests for app.caisse.periods.

Testing approach:
    - unittest
    - Temporary SQLite database per test
    - Real schema.sql and SQLite triggers
    - Production database is never modified

Run from the project root:
    uv run python -m unittest tests.test_periods -v

============================================================
"""

import sqlite3
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from app.caisse import periods, transactions
from app.database import connection as database


class TestFinancialPeriods(unittest.TestCase):
    """Integration tests for weekly periods and cumulative allocation."""

    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.test_root = Path(self.temp_directory.name)
        self.test_database_dir = self.test_root / "data"
        self.test_database_path = self.test_database_dir / "test_malekesa.db"

        self.database_patches = [
            patch.object(database, "DATABASE_DIR", self.test_database_dir),
            patch.object(database, "DATABASE_PATH", self.test_database_path),
        ]

        for item in self.database_patches:
            item.start()

        database.initialize_database()

    def tearDown(self):
        for item in reversed(self.database_patches):
            item.stop()

        self.temp_directory.cleanup()

    # --------------------------------------------------------
    # HELPER METHODS
    # --------------------------------------------------------

    def create_period(
        self,
        name="Semaine test",
        start="2026-12-14",
        end="2026-12-20",
    ):
        return periods.ouvrir_periode(name, start, end)

    def add_income(self, period_id, amount=100_000, day="2026-12-14"):
        return transactions.ajouter_transaction(
            period_id=period_id,
            transaction_date=day,
            transaction_type="ENTREE",
            description="Recettes de mouture",
            entry_amount=amount,
        )

    def add_expense(self, period_id, amount=20_000, day="2026-12-15"):
        return transactions.ajouter_transaction(
            period_id=period_id,
            transaction_date=day,
            transaction_type="SORTIE",
            description="Achat de carburant",
            exit_amount=amount,
        )

    def fetchone(self, sql, params=()):
        conn = database.get_connection()

        try:
            return conn.execute(sql, params).fetchone()
        finally:
            conn.close()

    # --------------------------------------------------------
    # PERIOD CREATION AND VALIDATION
    # --------------------------------------------------------

    def test_01_open_valid_seven_day_period(self):
        period_id = self.create_period()
        period = periods.get_period(period_id)

        self.assertIsNotNone(period)
        self.assertEqual(period["period_name"], "Semaine test")
        self.assertEqual(period["status"], "OPEN")
        self.assertEqual(period["currency"], "CDF")
        self.assertEqual(period["start_date"], "2026-12-14")
        self.assertEqual(period["end_date"], "2026-12-20")

    def test_02_reject_period_not_seven_days(self):
        with self.assertRaises(ValueError):
            periods.ouvrir_periode(
                "Période invalide", "2026-12-14", "2026-12-19"
            )

    def test_03_reject_invalid_date(self):
        with self.assertRaises(ValueError):
            periods.ouvrir_periode(
                "Date invalide", "14-12-2026", "20-12-2026"
            )

    def test_04_reject_overlapping_period(self):
        self.create_period()

        with self.assertRaises(sqlite3.IntegrityError):
            periods.ouvrir_periode(
                "Période chevauchante", "2026-12-20", "2026-12-26"
            )

    def test_05_reject_duplicate_period_name(self):
        self.create_period()

        with self.assertRaises(sqlite3.IntegrityError):
            periods.ouvrir_periode(
                "Semaine test", "2026-12-21", "2026-12-27"
            )

    def test_06_reject_non_cdf_period(self):
        with self.assertRaises(ValueError):
            periods.ouvrir_periode(
                "Période USD", "2026-12-21", "2026-12-27", currency="USD"
            )

    def test_07_reject_blank_period_name(self):
        with self.assertRaises(ValueError):
            periods.ouvrir_periode(
                "   ", "2026-12-21", "2026-12-27"
            )

    # --------------------------------------------------------
    # TRANSACTION REGISTRATION
    # --------------------------------------------------------

    def test_08_register_income_transaction(self):
        period_id = self.create_period()
        transaction_id = self.add_income(period_id, 150_000)

        self.assertGreater(transaction_id, 0)

        period = periods.get_period(period_id)

        self.assertEqual(period["total_entries"], 150_000)
        self.assertEqual(period["total_expenses"], 0)
        self.assertEqual(period["balance_amount"], 150_000)

    def test_09_register_expense_transaction(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_000)
        self.add_expense(period_id, 25_000)

        period = periods.get_period(period_id)

        self.assertEqual(period["total_entries"], 100_000)
        self.assertEqual(period["total_expenses"], 25_000)
        self.assertEqual(period["balance_amount"], 75_000)

    def test_10_register_mixed_transaction(self):
        period_id = self.create_period()

        transaction_id = transactions.ajouter_transaction(
            period_id=period_id,
            transaction_date="2026-12-16",
            transaction_type="MIXTE",
            description="Opération combinée",
            entry_amount=50_000,
            exit_amount=10_000,
        )

        self.assertGreater(transaction_id, 0)

        period = periods.get_period(period_id)

        self.assertEqual(period["balance_amount"], 40_000)

    def test_11_reject_transaction_outside_period(self):
        period_id = self.create_period()

        with self.assertRaises(ValueError):
            self.add_income(period_id, day="2026-12-21")

    def test_12_reject_fractional_cdf_amount(self):
        period_id = self.create_period()

        with self.assertRaises(ValueError):
            self.add_income(period_id, amount=1000.50)

    def test_13_reject_negative_amount(self):
        period_id = self.create_period()

        with self.assertRaises(ValueError):
            self.add_income(period_id, amount=-100)

    def test_14_reject_zero_amount_transaction(self):
        period_id = self.create_period()

        with self.assertRaises(ValueError):
            self.add_income(period_id, amount=0)

    def test_15_reject_inconsistent_transaction_type(self):
        period_id = self.create_period()

        with self.assertRaises(ValueError):
            transactions.ajouter_transaction(
                period_id=period_id,
                transaction_date="2026-12-14",
                transaction_type="ENTREE",
                description="Type incohérent",
                entry_amount=10_000,
                exit_amount=2_000,
            )

    def test_16_reject_non_cdf_transaction(self):
        period_id = self.create_period()

        with self.assertRaises(ValueError):
            transactions.ajouter_transaction(
                period_id=period_id,
                transaction_date="2026-12-14",
                transaction_type="ENTREE",
                description="Transaction USD",
                entry_amount=10_000,
                currency="USD",
            )

    # --------------------------------------------------------
    # PERIOD RETRIEVAL
    # --------------------------------------------------------

    def test_17_get_open_period(self):
        period_id = self.create_period()
        current = periods.get_open_period()

        self.assertEqual(current["id"], period_id)

    def test_18_list_periods_by_status(self):
        first_id = self.create_period()

        self.create_period(
            name="Semaine suivante",
            start="2026-12-21",
            end="2026-12-27",
        )

        open_periods = periods.lister_periodes(status="OPEN")

        self.assertEqual(len(open_periods), 2)

        self.assertEqual(
            {item["id"] for item in open_periods},
            {first_id, first_id + 1},
        )

    def test_19_get_missing_period_returns_none(self):
        self.assertIsNone(periods.get_period(999999))

    def test_20_period_summary_view(self):
        period_id = self.create_period()

        self.add_income(period_id, 80_000)

        summary = periods.get_period_summary(period_id)

        self.assertIsNotNone(summary)
        self.assertEqual(summary["period_id"], period_id)
        self.assertEqual(summary["total_entries"], 80_000)
        self.assertEqual(summary["transaction_count"], 1)
        self.assertEqual(summary["allocation_count"], 0)

    # --------------------------------------------------------
    # EXACT ALLOCATION CALCULATION
    # --------------------------------------------------------

    def test_21_exact_allocation_rounding_preserves_balance(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_003)

        closed = periods.fermer_periode(period_id)
        allocations = periods.get_allocations(period_id)

        self.assertEqual(closed["status"], "CLOSED")
        self.assertEqual(len(allocations), 8)

        self.assertEqual(
            sum(item["allocation_amount"] for item in allocations),
            100_003,
        )

        self.assertEqual(
            sum(item["percentage_basis_points"] for item in allocations),
            10_000,
        )

    def test_22_close_period_after_expenses_uses_net_balance(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_000)
        self.add_expense(period_id, 20_000)

        periods.fermer_periode(period_id)

        allocations = periods.get_allocations(period_id)

        self.assertEqual(
            sum(item["allocation_amount"] for item in allocations),
            80_000,
        )

    def test_23_closing_creates_all_eight_official_categories(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_000)

        periods.fermer_periode(period_id)

        allocations = periods.get_allocations(period_id)

        actual_names = {
            item["category_name"] for item in allocations
        }

        expected_names = {
            "Personnel",
            "Carburant et Lubrifiant",
            "Entretien et Réparation",
            "Pièces de Rechange",
            "Gestion et Administration",
            "Contributions et Taxes",
            "Amortissement",
            "Rétribution du Capital",
        }

        self.assertEqual(actual_names, expected_names)

    def test_24_reject_closing_zero_balance(self):
        period_id = self.create_period()

        with self.assertRaises(ValueError):
            periods.fermer_periode(period_id)

        self.assertEqual(
            periods.get_period(period_id)["status"],
            "OPEN",
        )

        self.assertEqual(
            periods.get_allocations(period_id),
            [],
        )

    def test_25_reject_closing_negative_balance(self):
        period_id = self.create_period()

        self.add_expense(period_id, 10_000)

        with self.assertRaises(ValueError):
            periods.fermer_periode(period_id)

        self.assertEqual(
            periods.get_period(period_id)["status"],
            "OPEN",
        )

        self.assertEqual(
            periods.get_allocations(period_id),
            [],
        )

    def test_26_reject_closing_period_twice(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_000)

        periods.fermer_periode(period_id)

        with self.assertRaises(ValueError):
            periods.fermer_periode(period_id)

    def test_27_closed_period_rejects_new_transaction(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_000)

        periods.fermer_periode(period_id)

        with self.assertRaises(ValueError):
            self.add_income(period_id, 1_000)

    def test_28_closing_timestamp_is_recorded(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_000)

        closed = periods.fermer_periode(period_id)

        self.assertIsNotNone(closed["closed_at"])
        self.assertEqual(closed["status"], "CLOSED")

    def test_29_allocations_appear_in_period_summary(self):
        period_id = self.create_period()

        self.add_income(period_id, 100_000)

        periods.fermer_periode(period_id)

        summary = periods.get_period_summary(period_id)

        self.assertEqual(summary["allocation_count"], 8)
        self.assertEqual(summary["status"], "CLOSED")


if __name__ == "__main__":
    unittest.main(verbosity=2)