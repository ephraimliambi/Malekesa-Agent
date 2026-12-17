"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Full Financial Workflow Integration Tests

File:
    tests/test_financial_workflow.py

Description:
    Verify that the complete financial engine works
    as one integrated system.

Modules tested:
    1. periods.py
    2. transactions.py
    3. reports.py
    4. SQLite database and triggers

Accounting rules:
    - Currency: CDF only.
    - One financial period = seven days.
    - One period = one closing.
    - Eight allocation categories.
    - Allocation percentages = 100%.
    - Allocation base = Entries - Expenses.
    - Closed periods are immutable.
    - Negative balances cannot be distributed.

Testing:
    pytest / unittest
    Temporary SQLite database

============================================================
"""

import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from app.caisse import periods
from app.caisse import transactions
from app.caisse import reports

from app.database import connection as database


class TestFinancialWorkflow(unittest.TestCase):

    """
    Full financial workflow integration tests.
    """

    # ========================================================
    # 1. DATABASE SETUP
    # ========================================================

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
                self.test_database_dir
            ),

            patch.object(
                database,
                "DATABASE_PATH",
                self.test_database_path
            ),

        ]

        for item in self.database_patches:
            item.start()

        database.initialize_database()

    # ========================================================
    # 2. DATABASE CLEANUP
    # ========================================================

    def tearDown(self):

        for item in reversed(self.database_patches):
            item.stop()

        self.temp_directory.cleanup()

    # ========================================================
    # 3. COMPLETE PROFIT WORKFLOW
    # ========================================================

    def test_complete_profitable_financial_workflow(self):

        """
        Test the entire financial workflow:

        1. Open a financial period.
        2. Register income.
        3. Register expenses.
        4. Retrieve transactions.
        5. Calculate financial totals.
        6. Calculate Solde à Ventiler.
        7. Close the financial period.
        8. Generate eight allocations.
        9. Verify allocation totals.
        10. Verify financial reports.
        """

        # ----------------------------------------------------
        # STEP 1: OPEN FINANCIAL PERIOD
        # ----------------------------------------------------

        period_id = periods.ouvrir_periode(

            period_name="Workflow Test - Week 01",

            start_date="2026-12-14",

            end_date="2026-12-20"

        )

        period = periods.get_period(period_id)

        self.assertIsNotNone(period)

        self.assertEqual(
            period["status"],
            "OPEN"
        )

        self.assertEqual(
            period["currency"],
            "CDF"
        )

        # ----------------------------------------------------
        # STEP 2: REGISTER INCOME
        # ----------------------------------------------------

        income_id = transactions.ajouter_transaction(

            period_id=period_id,

            transaction_date="2026-12-14",

            transaction_type="ENTREE",

            description="Recettes de mouture",

            entry_amount=100_000,

            exit_amount=0

        )

        self.assertIsNotNone(income_id)

        # ----------------------------------------------------
        # STEP 3: REGISTER EXPENSES
        # ----------------------------------------------------

        expense_id = transactions.ajouter_transaction(

            period_id=period_id,

            transaction_date="2026-12-15",

            transaction_type="SORTIE",

            description="Achat de carburant",

            entry_amount=0,

            exit_amount=20_000

        )

        self.assertIsNotNone(expense_id)

        # ----------------------------------------------------
        # STEP 4: RETRIEVE TRANSACTIONS
        # ----------------------------------------------------

        income = transactions.get_transaction(income_id)

        expense = transactions.get_transaction(expense_id)

        self.assertEqual(
            income["entry_amount"],
            100_000
        )

        self.assertEqual(
            expense["exit_amount"],
            20_000
        )

        transaction_list = transactions.lister_transactions(
            period_id
        )

        self.assertEqual(
            len(transaction_list),
            2
        )

        # ----------------------------------------------------
        # STEP 5: VERIFY FINANCIAL TOTALS
        # ----------------------------------------------------

        totals = transactions.get_period_totals(
            period_id
        )

        self.assertIsNotNone(totals)

        self.assertEqual(
            totals["total_entries"],
            100_000
        )

        self.assertEqual(
            totals["total_expenses"],
            20_000
        )

        self.assertEqual(
            totals["balance_amount"],
            80_000
        )

        # Verify currency through the financial period.
        # Do not assume get_period_totals() returns currency.

        period = periods.get_period(period_id)

        self.assertEqual(
            period["currency"],
            "CDF"
        )

        # ----------------------------------------------------
        # STEP 6: VERIFY SOLDE À VENTILER
        # ----------------------------------------------------

        balance = transactions.calculer_solde_a_ventiler(
            period_id
        )

        self.assertEqual(
            balance,
            80_000
        )

        result = transactions.get_period_result(
            period_id
        )

        self.assertEqual(
            result["financial_result"],
            "BENEFICE"
        )

        # ----------------------------------------------------
        # STEP 7: CLOSE FINANCIAL PERIOD
        # ----------------------------------------------------

        closed_period = periods.fermer_periode(
            period_id
        )

        self.assertEqual(
            closed_period["status"],
            "CLOSED"
        )

        self.assertIsNotNone(
            closed_period["closed_at"]
        )

        # ----------------------------------------------------
        # STEP 8: VERIFY EIGHT ALLOCATIONS
        # ----------------------------------------------------

        allocations = periods.get_allocations(
            period_id
        )

        self.assertEqual(
            len(allocations),
            8
        )

        # ----------------------------------------------------
        # STEP 9: VERIFY ALLOCATION PERCENTAGES
        # ----------------------------------------------------

        total_percentage = sum(

            allocation["percentage_basis_points"]

            for allocation in allocations

        )

        self.assertEqual(
            total_percentage,
            10_000
        )

        # ----------------------------------------------------
        # STEP 10: VERIFY DISTRIBUTED AMOUNT
        # ----------------------------------------------------

        distributed_amount = sum(

            allocation["allocation_amount"]

            for allocation in allocations

        )

        self.assertEqual(
            distributed_amount,
            80_000
        )

        # ----------------------------------------------------
        # STEP 11: VERIFY FINANCIAL REPORTS
        # ----------------------------------------------------

        financial_report = reports.get_rapport_financier(
            period_id
        )

        allocation_report = reports.get_rapport_allocations(
            period_id
        )

        self.assertIsNotNone(
            financial_report
        )

        self.assertIsNotNone(
            allocation_report
        )

        # ----------------------------------------------------
        # STEP 12: VERIFY DATABASE SUMMARY
        # ----------------------------------------------------

        summary = periods.get_period_summary(
            period_id
        )

        self.assertIsNotNone(summary)

        self.assertEqual(
            summary["status"],
            "CLOSED"
        )

        self.assertEqual(
            summary["total_entries"],
            100_000
        )

        self.assertEqual(
            summary["total_expenses"],
            20_000
        )

        self.assertEqual(
            summary["balance_amount"],
            80_000
        )

        self.assertEqual(
            summary["transaction_count"],
            2
        )

        self.assertEqual(
            summary["allocation_count"],
            8
        )

    # ========================================================
    # 4. CLOSED PERIOD IMMUTABILITY
    # ========================================================

    def test_closed_period_rejects_new_transactions(self):

        period_id = periods.ouvrir_periode(

            "Immutability Test",

            "2026-12-14",

            "2026-12-20"

        )

        transactions.ajouter_transaction(

            period_id=period_id,

            transaction_date="2026-12-14",

            transaction_type="ENTREE",

            description="Test income",

            entry_amount=100_000,

            exit_amount=0

        )

        periods.fermer_periode(period_id)

        with self.assertRaises(ValueError):

            transactions.ajouter_transaction(

                period_id=period_id,

                transaction_date="2026-12-16",

                transaction_type="ENTREE",

                description="Forbidden transaction",

                entry_amount=10_000,

                exit_amount=0

            )

    # ========================================================
    # 5. NEGATIVE BALANCE PROTECTION
    # ========================================================

    def test_negative_balance_cannot_be_allocated(self):

        period_id = periods.ouvrir_periode(

            "Loss Test",

            "2026-12-21",

            "2026-12-27"

        )

        transactions.ajouter_transaction(

            period_id=period_id,

            transaction_date="2026-12-21",

            transaction_type="ENTREE",

            description="Income",

            entry_amount=10_000,

            exit_amount=0

        )

        transactions.ajouter_transaction(

            period_id=period_id,

            transaction_date="2026-12-22",

            transaction_type="SORTIE",

            description="Expenses",

            entry_amount=0,

            exit_amount=20_000

        )

        balance = transactions.calculer_solde_a_ventiler(
            period_id
        )

        self.assertEqual(
            balance,
            -10_000
        )

        with self.assertRaises(ValueError):

            periods.fermer_periode(period_id)

        period = periods.get_period(period_id)

        self.assertEqual(
            period["status"],
            "OPEN"
        )

        allocations = periods.get_allocations(
            period_id
        )

        self.assertEqual(
            len(allocations),
            0
        )

    # ========================================================
    # 6. PREVENT DOUBLE CLOSING
    # ========================================================

    def test_financial_period_cannot_be_closed_twice(self):

        period_id = periods.ouvrir_periode(

            "Double Closing Test",

            "2026-12-28",

            "2027-01-03"

        )

        transactions.ajouter_transaction(

            period_id=period_id,

            transaction_date="2026-12-28",

            transaction_type="ENTREE",

            description="Income",

            entry_amount=50_000,

            exit_amount=0

        )

        periods.fermer_periode(period_id)

        with self.assertRaises(ValueError):

            periods.fermer_periode(period_id)

        allocations = periods.get_allocations(
            period_id
        )

        self.assertEqual(
            len(allocations),
            8
        )


# ============================================================
# END OF FINANCIAL WORKFLOW TESTS
# ============================================================


if __name__ == "__main__":

    unittest.main(verbosity=2)