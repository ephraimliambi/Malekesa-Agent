"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Financial Transaction Management Test Suite

File:
    tests/test_transactions.py

Description:
    Integration tests for app.caisse.transactions.

Testing approach:
    - unittest
    - Temporary SQLite database per test
    - Real schema.sql and SQLite triggers
    - Production database is never modified

Run from the project root:
    uv run python -m unittest tests.test_transactions -v

============================================================
"""

import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from app.caisse import periods, transactions
from app.database import connection as database


class TestFinancialTransactions(unittest.TestCase):
    """Integration tests for financial transactions."""

    def setUp(self):

        self.temp_directory = tempfile.TemporaryDirectory()

        self.test_root = Path(self.temp_directory.name)

        self.test_database_dir = self.test_root / "data"

        self.test_database_path = (
            self.test_database_dir / "test_malekesa.db"
        )

        self.database_patches = [
            patch.object(
                database,
                "DATABASE_DIR",
                self.test_database_dir,
            ),
            patch.object(
                database,
                "DATABASE_PATH",
                self.test_database_path,
            ),
        ]

        for item in self.database_patches:
            item.start()

        database.initialize_database()

        self.period_id = periods.ouvrir_periode(
            "Semaine test",
            "2026-12-14",
            "2026-12-20",
        )

    def tearDown(self):

        for item in reversed(self.database_patches):
            item.stop()

        self.temp_directory.cleanup()

    # --------------------------------------------------------
    # HELPER METHODS
    # --------------------------------------------------------

    def add_income(self, amount=100_000, day="2026-12-14"):

        return transactions.ajouter_transaction(
            period_id=self.period_id,
            transaction_date=day,
            transaction_type="ENTREE",
            description="Recettes de mouture",
            entry_amount=amount,
        )

    def add_expense(self, amount=20_000, day="2026-12-15"):

        return transactions.ajouter_transaction(
            period_id=self.period_id,
            transaction_date=day,
            transaction_type="SORTIE",
            description="Achat de carburant",
            exit_amount=amount,
        )

    # --------------------------------------------------------
    # TRANSACTION REGISTRATION
    # --------------------------------------------------------

    def test_01_register_income(self):

        transaction_id = self.add_income(150_000)

        self.assertGreater(transaction_id, 0)

        result = transactions.get_period_totals(self.period_id)

        self.assertEqual(result["total_entries"], 150_000)
        self.assertEqual(result["total_expenses"], 0)
        self.assertEqual(result["balance_amount"], 150_000)

    def test_02_register_expense(self):

        self.add_expense(25_000)

        result = transactions.get_period_totals(self.period_id)

        self.assertEqual(result["total_entries"], 0)
        self.assertEqual(result["total_expenses"], 25_000)
        self.assertEqual(result["balance_amount"], -25_000)

    def test_03_register_mixed_transaction(self):

        transaction_id = transactions.ajouter_transaction(
            period_id=self.period_id,
            transaction_date="2026-12-16",
            transaction_type="MIXTE",
            description="Opération combinée",
            entry_amount=50_000,
            exit_amount=10_000,
        )

        self.assertGreater(transaction_id, 0)

        result = transactions.get_period_totals(self.period_id)

        self.assertEqual(result["total_entries"], 50_000)
        self.assertEqual(result["total_expenses"], 10_000)
        self.assertEqual(result["balance_amount"], 40_000)

    # --------------------------------------------------------
    # INPUT VALIDATION
    # --------------------------------------------------------

    def test_04_reject_negative_entry(self):

        with self.assertRaises(ValueError):
            self.add_income(-100)

    def test_05_reject_negative_expense(self):

        with self.assertRaises(ValueError):
            self.add_expense(-100)

    def test_06_reject_float_amount(self):

        with self.assertRaises(ValueError):
            self.add_income(1000.50)

    def test_07_reject_string_amount(self):

        with self.assertRaises(ValueError):
            self.add_income("1000")

    def test_08_reject_boolean_amount(self):

        with self.assertRaises(ValueError):
            self.add_income(True)

    def test_09_reject_zero_transaction(self):

        with self.assertRaises(ValueError):
            self.add_income(0)

    def test_10_reject_invalid_transaction_type(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=self.period_id,
                transaction_date="2026-12-14",
                transaction_type="INVALID",
                description="Transaction invalide",
                entry_amount=10_000,
            )

    def test_11_reject_empty_description(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=self.period_id,
                transaction_date="2026-12-14",
                transaction_type="ENTREE",
                description="   ",
                entry_amount=10_000,
            )

    def test_12_reject_invalid_date(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=self.period_id,
                transaction_date="14-12-2026",
                transaction_type="ENTREE",
                description="Date invalide",
                entry_amount=10_000,
            )

    def test_13_reject_date_outside_period(self):

        with self.assertRaises(ValueError):

            self.add_income(
                10_000,
                day="2026-12-21",
            )

    def test_14_reject_non_cdf_currency(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=self.period_id,
                transaction_date="2026-12-14",
                transaction_type="ENTREE",
                description="Transaction USD",
                entry_amount=10_000,
                currency="USD",
            )

    def test_15_reject_inconsistent_income_type(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=self.period_id,
                transaction_date="2026-12-14",
                transaction_type="ENTREE",
                description="Type incohérent",
                entry_amount=10_000,
                exit_amount=2_000,
            )

    def test_16_reject_inconsistent_expense_type(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=self.period_id,
                transaction_date="2026-12-14",
                transaction_type="SORTIE",
                description="Type incohérent",
                entry_amount=10_000,
                exit_amount=2_000,
            )

    def test_17_reject_invalid_period_id(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=-1,
                transaction_date="2026-12-14",
                transaction_type="ENTREE",
                description="Période invalide",
                entry_amount=10_000,
            )

    def test_18_reject_missing_period(self):

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(
                period_id=999999,
                transaction_date="2026-12-14",
                transaction_type="ENTREE",
                description="Période inexistante",
                entry_amount=10_000,
            )

    # --------------------------------------------------------
    # TRANSACTION RETRIEVAL BY ID
    # --------------------------------------------------------

    def test_19_get_transaction_by_id(self):

        transaction_id = self.add_income(100_000)

        result = transactions.get_transaction(transaction_id)

        self.assertIsNotNone(result)

        self.assertEqual(result["id"], transaction_id)
        self.assertEqual(result["period_id"], self.period_id)
        self.assertEqual(result["transaction_type"], "ENTREE")
        self.assertEqual(result["entry_amount"], 100_000)
        self.assertEqual(result["currency"], "CDF")

    def test_20_get_missing_transaction_returns_none(self):

        result = transactions.get_transaction(999999)

        self.assertIsNone(result)

    def test_21_reject_invalid_transaction_id(self):

        with self.assertRaises(ValueError):
            transactions.get_transaction(-1)

    # --------------------------------------------------------
    # TRANSACTION LISTING
    # --------------------------------------------------------

    def test_22_list_transactions_by_period(self):

        self.add_income(100_000)
        self.add_expense(20_000)

        result = transactions.lister_transactions(self.period_id)

        self.assertEqual(len(result), 2)

    def test_23_list_transactions_chronologically(self):

        self.add_income(
            100_000,
            day="2026-12-16",
        )

        self.add_expense(
            20_000,
            day="2026-12-15",
        )

        result = transactions.lister_transactions(self.period_id)

        dates = [
            item["transaction_date"]
            for item in result
        ]

        self.assertEqual(
            dates,
            [
                "2026-12-15",
                "2026-12-16",
            ],
        )

    def test_24_empty_period_returns_empty_list(self):

        result = transactions.lister_transactions(self.period_id)

        self.assertEqual(result, [])

    def test_25_reject_listing_missing_period(self):

        with self.assertRaises(ValueError):
            transactions.lister_transactions(999999)

    # --------------------------------------------------------
    # PERIOD TOTALS
    # --------------------------------------------------------

    def test_26_calculate_period_totals(self):

        self.add_income(100_000)
        self.add_expense(20_000)

        result = transactions.get_period_totals(self.period_id)

        self.assertEqual(result["total_entries"], 100_000)
        self.assertEqual(result["total_expenses"], 20_000)
        self.assertEqual(result["balance_amount"], 80_000)

    def test_27_empty_period_totals(self):

        result = transactions.get_period_totals(self.period_id)

        self.assertEqual(result["total_entries"], 0)
        self.assertEqual(result["total_expenses"], 0)
        self.assertEqual(result["balance_amount"], 0)

    def test_28_missing_period_totals_returns_none(self):

        result = transactions.get_period_totals(999999)

        self.assertIsNone(result)

    # --------------------------------------------------------
    # SOLDE À VENTILER
    # --------------------------------------------------------

    def test_29_calculate_positive_balance(self):

        self.add_income(100_000)
        self.add_expense(20_000)

        result = transactions.calculer_solde_a_ventiler(
            self.period_id
        )

        self.assertEqual(result, 80_000)

    def test_30_calculate_zero_balance(self):

        self.add_income(100_000)
        self.add_expense(100_000)

        result = transactions.calculer_solde_a_ventiler(
            self.period_id
        )

        self.assertEqual(result, 0)

    def test_31_calculate_negative_balance(self):

        self.add_income(80_000)
        self.add_expense(120_000)

        result = transactions.calculer_solde_a_ventiler(
            self.period_id
        )

        self.assertEqual(result, -40_000)

    def test_32_missing_period_balance_raises_error(self):

        with self.assertRaises(ValueError):

            transactions.calculer_solde_a_ventiler(999999)

    # --------------------------------------------------------
    # FINANCIAL RESULT
    # --------------------------------------------------------

    def test_33_financial_result_benefice(self):

        self.add_income(100_000)
        self.add_expense(20_000)

        result = transactions.get_period_result(self.period_id)

        self.assertEqual(result["financial_result"], "BENEFICE")
        self.assertEqual(result["balance_amount"], 80_000)

    def test_34_financial_result_equilibre(self):

        self.add_income(100_000)
        self.add_expense(100_000)

        result = transactions.get_period_result(self.period_id)

        self.assertEqual(result["financial_result"], "EQUILIBRE")
        self.assertEqual(result["balance_amount"], 0)

    def test_35_financial_result_perte(self):

        self.add_income(80_000)
        self.add_expense(120_000)

        result = transactions.get_period_result(self.period_id)

        self.assertEqual(result["financial_result"], "PERTE")
        self.assertEqual(result["balance_amount"], -40_000)

    def test_36_missing_period_result_raises_error(self):

        with self.assertRaises(ValueError):
            transactions.get_period_result(999999)


if __name__ == "__main__":
    unittest.main(verbosity=2)