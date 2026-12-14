-- ============================================================
-- MALEKESA AGENT
-- ============================================================
-- Database: Rice Mill Financial Management System
-- Location: Malekesa, Democratic Republic of Congo
-- File: app/database/schema.sql
-- Database Engine: SQLite
--
-- PHASE A: DATABASE FINALIZATION
--
-- Features:
--   1. Allocation Categories
--   2. Financial Periods
--   3. Financial Transactions
--   4. Financial Allocations
--   5. Period Constraints
--   6. Automatic Financial Totals
--   7. Transaction Validation
--   8. Financial Immutability
--   9. Allocation Validation
--  10. Financial Closing Validation
--
-- Financial Rules:
--   - One period = One week.
--   - One period = One financial closing.
--   - One period = Eight allocations.
--   - Allocation percentages = 100%.
--   - Balance = Total Entries - Total Expenses.
--   - Allocations calculated on Solde à Ventiler.
--   - CDF stored in whole francs.
--   - USD stored in cents.
--
-- ============================================================


PRAGMA foreign_keys = ON;


-- ============================================================
-- 1. ALLOCATION CATEGORIES
-- ============================================================

CREATE TABLE IF NOT EXISTS allocation_categories (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    name TEXT NOT NULL UNIQUE,

    percentage_basis_points INTEGER NOT NULL
        CHECK (
            percentage_basis_points >= 0
            AND percentage_basis_points <= 10000
        ),

    description TEXT,

    is_active INTEGER NOT NULL DEFAULT 1
        CHECK (is_active IN (0, 1)),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP

);


-- ============================================================
-- 2. FINANCIAL PERIODS
--
-- One period = Seven consecutive days.
--
-- Status:
--   OPEN   = Transactions and allocations permitted.
--   CLOSED = Financial records permanently locked.
--
-- Currency:
--   CDF = Whole francs.
--   USD = Cents.
-- ============================================================

CREATE TABLE IF NOT EXISTS financial_periods (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    period_name TEXT NOT NULL UNIQUE,

    start_date TEXT NOT NULL,

    end_date TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (
            status IN ('OPEN', 'CLOSED')
        ),

    total_entries INTEGER NOT NULL DEFAULT 0
        CHECK (total_entries >= 0),

    total_expenses INTEGER NOT NULL DEFAULT 0
        CHECK (total_expenses >= 0),

    balance_amount INTEGER NOT NULL DEFAULT 0,

    currency TEXT NOT NULL DEFAULT 'CDF'
        CHECK (
            currency IN ('CDF', 'USD')
        ),

    closed_at TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CHECK (
        date(start_date) IS NOT NULL
        AND date(start_date) = start_date
    ),

    CHECK (
        date(end_date) IS NOT NULL
        AND date(end_date) = end_date
    ),

    CHECK (
        julianday(end_date) - julianday(start_date) = 6
    ),

    CHECK (
        balance_amount = total_entries - total_expenses
    ),

    CHECK (
        (
            status = 'OPEN'
            AND closed_at IS NULL
        )
        OR
        (
            status = 'CLOSED'
            AND closed_at IS NOT NULL
        )
    )

);


-- ============================================================
-- 3. FINANCIAL TRANSACTIONS
--
-- Every transaction belongs to exactly one period.
--
-- Transaction Types:
--   ENTREE
--   SORTIE
--   MIXTE
--
-- Balance = Entry - Exit
-- ============================================================

CREATE TABLE IF NOT EXISTS transactions (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    period_id INTEGER NOT NULL,

    transaction_date TEXT NOT NULL,

    transaction_type TEXT NOT NULL
        CHECK (
            transaction_type IN (
                'ENTREE',
                'SORTIE',
                'MIXTE'
            )
        ),

    description TEXT NOT NULL,

    entry_amount INTEGER NOT NULL DEFAULT 0
        CHECK (entry_amount >= 0),

    exit_amount INTEGER NOT NULL DEFAULT 0
        CHECK (exit_amount >= 0),

    balance_amount INTEGER
        GENERATED ALWAYS AS (
            entry_amount - exit_amount
        ) STORED,

    currency TEXT NOT NULL DEFAULT 'CDF'
        CHECK (
            currency IN ('CDF', 'USD')
        ),

    reference TEXT UNIQUE,

    recorded_by TEXT,

    notes TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (period_id)
        REFERENCES financial_periods(id)
        ON DELETE RESTRICT,

    CHECK (
        entry_amount > 0 OR exit_amount > 0
    ),

    CHECK (
        (
            transaction_type = 'ENTREE'
            AND entry_amount > 0
            AND exit_amount = 0
        )
        OR
        (
            transaction_type = 'SORTIE'
            AND exit_amount > 0
            AND entry_amount = 0
        )
        OR
        (
            transaction_type = 'MIXTE'
            AND entry_amount > 0
            AND exit_amount > 0
        )
    ),

    CHECK (
        date(transaction_date) IS NOT NULL
        AND date(transaction_date) = transaction_date
    )

);


-- ============================================================
-- 4. FINANCIAL ALLOCATIONS
--
-- Option B: Cumulative Allocation.
--
-- Allocations belong to financial periods,
-- NOT individual transactions.
--
-- One period = Eight allocations = 100%.
--
-- Allocation basis:
-- Solde à Ventiler = Total Entries - Total Expenses.
-- ============================================================

CREATE TABLE IF NOT EXISTS allocations (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    period_id INTEGER NOT NULL,

    category_id INTEGER NOT NULL,

    percentage_basis_points INTEGER NOT NULL
        CHECK (
            percentage_basis_points >= 0
            AND percentage_basis_points <= 10000
        ),

    allocation_amount INTEGER NOT NULL
        CHECK (allocation_amount >= 0),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (period_id)
        REFERENCES financial_periods(id)
        ON DELETE RESTRICT,

    FOREIGN KEY (category_id)
        REFERENCES allocation_categories(id)
        ON DELETE RESTRICT,

    UNIQUE (period_id, category_id)

);


-- ============================================================
-- 5. DATABASE INDEXES
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_transactions_date
ON transactions(transaction_date);

CREATE INDEX IF NOT EXISTS idx_transactions_type
ON transactions(transaction_type);

CREATE INDEX IF NOT EXISTS idx_transactions_created
ON transactions(created_at);

CREATE INDEX IF NOT EXISTS idx_transactions_period
ON transactions(period_id);

CREATE INDEX IF NOT EXISTS idx_allocations_period
ON allocations(period_id);

CREATE INDEX IF NOT EXISTS idx_allocations_category
ON allocations(category_id);

CREATE INDEX IF NOT EXISTS idx_periods_status
ON financial_periods(status);

CREATE INDEX IF NOT EXISTS idx_periods_dates
ON financial_periods(start_date, end_date);


-- ============================================================
-- 6. OFFICIAL ALLOCATION CONFIGURATION
--
-- TOTAL = 100%
-- TOTAL BASIS POINTS = 10000
-- ============================================================

INSERT OR IGNORE INTO allocation_categories
    (name, percentage_basis_points, description)

VALUES

(
    'Personnel',
    2000,
    'Allocation destinée au personnel du moulin.'
),

(
    'Carburant et Lubrifiant',
    2700,
    'Carburant et lubrifiants pour les opérations.'
),

(
    'Entretien et Réparation',
    500,
    'Entretien et réparation des équipements.'
),

(
    'Pièces de Rechange',
    800,
    'Achat de pièces de rechange.'
),

(
    'Gestion et Administration',
    1000,
    'Dépenses administratives et de gestion.'
),

(
    'Contributions et Taxes',
    500,
    'Contributions et obligations fiscales.'
),

(
    'Amortissement',
    1500,
    'Réserve destinée à l amortissement des équipements.'
),

(
    'Rétribution du Capital',
    1000,
    'Rémunération du capital investi.'
);


-- ============================================================
-- 7. FINANCIAL PERIOD VALIDATION
--
-- Requirements:
--   - Exactly seven days.
--   - Valid dates.
--   - No overlapping periods.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS validate_period_insert

BEFORE INSERT ON financial_periods

BEGIN

    SELECT CASE

        WHEN julianday(NEW.end_date)
           - julianday(NEW.start_date) != 6

        THEN RAISE(
            ABORT,
            'A financial period must contain exactly seven days.'
        )

    END;


    SELECT CASE

        WHEN EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE NEW.start_date <= end_date

              AND NEW.end_date >= start_date

        )

        THEN RAISE(
            ABORT,
            'Financial periods cannot overlap.'
        )

    END;

END;


CREATE TRIGGER IF NOT EXISTS validate_period_update

BEFORE UPDATE OF start_date, end_date

ON financial_periods

BEGIN

    SELECT CASE

        WHEN julianday(NEW.end_date)
           - julianday(NEW.start_date) != 6

        THEN RAISE(
            ABORT,
            'A financial period must contain exactly seven days.'
        )

    END;


    SELECT CASE

        WHEN EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE id != OLD.id

              AND NEW.start_date <= end_date

              AND NEW.end_date >= start_date

        )

        THEN RAISE(
            ABORT,
            'Financial periods cannot overlap.'
        )

    END;


    SELECT CASE

        WHEN EXISTS (

            SELECT 1

            FROM transactions

            WHERE period_id = OLD.id

        )

        AND (
            NEW.start_date != OLD.start_date
            OR NEW.end_date != OLD.end_date
        )

        THEN RAISE(
            ABORT,
            'Cannot change period dates after transactions exist.'
        )

    END;

END;


-- ============================================================
-- 8. TRANSACTION VALIDATION
--
-- Every transaction must:
--   - Belong to an existing period.
--   - Belong to an OPEN period.
--   - Have a date inside its period.
--   - Use the same currency as its period.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS validate_transaction_insert

BEFORE INSERT ON transactions

BEGIN

    SELECT CASE

        WHEN NOT EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE id = NEW.period_id

              AND status = 'OPEN'

        )

        THEN RAISE(
            ABORT,
            'Transaction requires an existing OPEN financial period.'
        )

    END;


    SELECT CASE

        WHEN NEW.transaction_date < (

            SELECT start_date

            FROM financial_periods

            WHERE id = NEW.period_id

        )

        OR NEW.transaction_date > (

            SELECT end_date

            FROM financial_periods

            WHERE id = NEW.period_id

        )

        THEN RAISE(
            ABORT,
            'Transaction date is outside the financial period.'
        )

    END;


    SELECT CASE

        WHEN NEW.currency != (

            SELECT currency

            FROM financial_periods

            WHERE id = NEW.period_id

        )

        THEN RAISE(
            ABORT,
            'Transaction currency must match period currency.'
        )

    END;

END;


CREATE TRIGGER IF NOT EXISTS validate_transaction_update

BEFORE UPDATE ON transactions

BEGIN

    SELECT CASE

        WHEN NOT EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE id = NEW.period_id

              AND status = 'OPEN'

        )

        THEN RAISE(
            ABORT,
            'Transaction requires an existing OPEN financial period.'
        )

    END;


    SELECT CASE

        WHEN NEW.transaction_date < (

            SELECT start_date

            FROM financial_periods

            WHERE id = NEW.period_id

        )

        OR NEW.transaction_date > (

            SELECT end_date

            FROM financial_periods

            WHERE id = NEW.period_id

        )

        THEN RAISE(
            ABORT,
            'Transaction date is outside the financial period.'
        )

    END;


    SELECT CASE

        WHEN NEW.currency != (

            SELECT currency

            FROM financial_periods

            WHERE id = NEW.period_id

        )

        THEN RAISE(
            ABORT,
            'Transaction currency must match period currency.'
        )

    END;


    SELECT CASE

        WHEN EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE id = OLD.period_id

              AND status = 'CLOSED'

        )

        THEN RAISE(
            ABORT,
            'Closed financial periods are immutable.'
        )

    END;

END;


-- ============================================================
-- 9. AUTOMATIC FINANCIAL TOTALS
--
-- Totals are recalculated directly from transactions.
--
-- This avoids manual financial total manipulation.
-- ============================================================


-- AFTER INSERT

CREATE TRIGGER IF NOT EXISTS update_totals_after_insert

AFTER INSERT ON transactions

BEGIN

    UPDATE financial_periods

    SET

        total_entries = (

            SELECT COALESCE(SUM(entry_amount), 0)

            FROM transactions

            WHERE period_id = NEW.period_id

        ),

        total_expenses = (

            SELECT COALESCE(SUM(exit_amount), 0)

            FROM transactions

            WHERE period_id = NEW.period_id

        ),

        balance_amount = (

            SELECT COALESCE(
                SUM(entry_amount - exit_amount), 0
            )

            FROM transactions

            WHERE period_id = NEW.period_id

        )

    WHERE id = NEW.period_id;

END;


-- AFTER UPDATE

CREATE TRIGGER IF NOT EXISTS update_totals_after_update

AFTER UPDATE ON transactions

BEGIN

    UPDATE financial_periods

    SET

        total_entries = (

            SELECT COALESCE(SUM(entry_amount), 0)

            FROM transactions

            WHERE period_id = OLD.period_id

        ),

        total_expenses = (

            SELECT COALESCE(SUM(exit_amount), 0)

            FROM transactions

            WHERE period_id = OLD.period_id

        ),

        balance_amount = (

            SELECT COALESCE(
                SUM(entry_amount - exit_amount), 0
            )

            FROM transactions

            WHERE period_id = OLD.period_id

        )

    WHERE id = OLD.period_id;


    UPDATE financial_periods

    SET

        total_entries = (

            SELECT COALESCE(SUM(entry_amount), 0)

            FROM transactions

            WHERE period_id = NEW.period_id

        ),

        total_expenses = (

            SELECT COALESCE(SUM(exit_amount), 0)

            FROM transactions

            WHERE period_id = NEW.period_id

        ),

        balance_amount = (

            SELECT COALESCE(
                SUM(entry_amount - exit_amount), 0
            )

            FROM transactions

            WHERE period_id = NEW.period_id

        )

    WHERE id = NEW.period_id;

END;


-- AFTER DELETE

CREATE TRIGGER IF NOT EXISTS update_totals_after_delete

AFTER DELETE ON transactions

BEGIN

    UPDATE financial_periods

    SET

        total_entries = (

            SELECT COALESCE(SUM(entry_amount), 0)

            FROM transactions

            WHERE period_id = OLD.period_id

        ),

        total_expenses = (

            SELECT COALESCE(SUM(exit_amount), 0)

            FROM transactions

            WHERE period_id = OLD.period_id

        ),

        balance_amount = (

            SELECT COALESCE(
                SUM(entry_amount - exit_amount), 0
            )

            FROM transactions

            WHERE period_id = OLD.period_id

        )

    WHERE id = OLD.period_id;

END;


-- ============================================================
-- 10. TRANSACTION IMMUTABILITY
--
-- Closed periods cannot receive new transactions,
-- updates or deletions.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS prevent_closed_transaction_delete

BEFORE DELETE ON transactions

WHEN EXISTS (

    SELECT 1

    FROM financial_periods

    WHERE id = OLD.period_id

      AND status = 'CLOSED'

)

BEGIN

    SELECT RAISE(
        ABORT,
        'Cannot delete transactions from a CLOSED period.'
    );

END;


-- ============================================================
-- 11. ALLOCATION VALIDATION
--
-- Requirements:
--   - Exactly eight active categories.
--   - Percentages total 100%.
--   - Category percentage matches official configuration.
--   - Allocation belongs to an OPEN period.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS validate_allocation_insert

BEFORE INSERT ON allocations

BEGIN

    SELECT CASE

        WHEN NOT EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE id = NEW.period_id

              AND status = 'OPEN'

        )

        THEN RAISE(
            ABORT,
            'Allocations require an existing OPEN financial period.'
        )

    END;


    SELECT CASE

        WHEN (

            SELECT COUNT(*)

            FROM allocation_categories

            WHERE is_active = 1

        ) != 8

        THEN RAISE(
            ABORT,
            'Exactly eight active allocation categories are required.'
        )

    END;


    SELECT CASE

        WHEN (

            SELECT COALESCE(
                SUM(percentage_basis_points), 0
            )

            FROM allocation_categories

            WHERE is_active = 1

        ) != 10000

        THEN RAISE(
            ABORT,
            'Official allocation percentages must total 100%.'
        )

    END;


    SELECT CASE

        WHEN NOT EXISTS (

            SELECT 1

            FROM allocation_categories

            WHERE id = NEW.category_id

              AND is_active = 1

              AND percentage_basis_points =
                  NEW.percentage_basis_points

        )

        THEN RAISE(
            ABORT,
            'Invalid allocation category or percentage.'
        )

    END;

END;


CREATE TRIGGER IF NOT EXISTS validate_allocation_update

BEFORE UPDATE ON allocations

BEGIN

    SELECT CASE

        WHEN EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE id = OLD.period_id

              AND status = 'CLOSED'

        )

        THEN RAISE(
            ABORT,
            'Closed financial periods are immutable.'
        )

    END;


    SELECT CASE

        WHEN NOT EXISTS (

            SELECT 1

            FROM financial_periods

            WHERE id = NEW.period_id

              AND status = 'OPEN'

        )

        THEN RAISE(
            ABORT,
            'Allocations require an OPEN financial period.'
        )

    END;


    SELECT CASE

        WHEN NOT EXISTS (

            SELECT 1

            FROM allocation_categories

            WHERE id = NEW.category_id

              AND is_active = 1

              AND percentage_basis_points =
                  NEW.percentage_basis_points

        )

        THEN RAISE(
            ABORT,
            'Invalid allocation category or percentage.'
        )

    END;

END;


CREATE TRIGGER IF NOT EXISTS prevent_closed_allocation_delete

BEFORE DELETE ON allocations

WHEN EXISTS (

    SELECT 1

    FROM financial_periods

    WHERE id = OLD.period_id

      AND status = 'CLOSED'

)

BEGIN

    SELECT RAISE(
        ABORT,
        'Cannot delete allocations from a CLOSED period.'
    );

END;


-- ============================================================
-- 12. ALLOCATION CATEGORY PROTECTION
--
-- Prevents changing official allocation rules after
-- allocations have been recorded.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS protect_allocated_category_update

BEFORE UPDATE ON allocation_categories

WHEN EXISTS (

    SELECT 1

    FROM allocations

    WHERE category_id = OLD.id

)

BEGIN

    SELECT RAISE(
        ABORT,
        'Cannot modify a category already used in allocations.'
    );

END;


CREATE TRIGGER IF NOT EXISTS protect_allocated_category_delete

BEFORE DELETE ON allocation_categories

WHEN EXISTS (

    SELECT 1

    FROM allocations

    WHERE category_id = OLD.id

)

BEGIN

    SELECT RAISE(
        ABORT,
        'Cannot delete a category already used in allocations.'
    );

END;


-- ============================================================
-- 13. FINANCIAL PERIOD IMMUTABILITY
--
-- Once CLOSED:
--   - Cannot reopen.
--   - Cannot modify period information.
--   - Cannot modify financial totals.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS prevent_closed_period_update

BEFORE UPDATE ON financial_periods

WHEN OLD.status = 'CLOSED'

BEGIN

    SELECT RAISE(
        ABORT,
        'Closed financial periods cannot be modified.'
    );

END;


CREATE TRIGGER IF NOT EXISTS prevent_period_delete

BEFORE DELETE ON financial_periods

BEGIN

    SELECT RAISE(
        ABORT,
        'Financial periods cannot be deleted.'
    );

END;


-- ============================================================
-- 14. FINANCIAL CLOSING VALIDATION
--
-- Before closing a period, validate:
--
--   1. Financial balance is positive.
--   2. Eight allocations exist.
--   3. Allocation percentages total 100%.
--   4. Allocation amounts equal financial balance.
--   5. All eight official categories are represented.
--   6. Allocation percentages match official configuration.
--   7. Financial totals match actual transactions.
--   8. Closing timestamp is provided.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS validate_financial_closing

BEFORE UPDATE OF status ON financial_periods

WHEN NEW.status = 'CLOSED'

 AND OLD.status = 'OPEN'

BEGIN


    -- --------------------------------------------------------
    -- 1. POSITIVE FINANCIAL BALANCE
    -- --------------------------------------------------------

    SELECT CASE

        WHEN NEW.balance_amount <= 0

        THEN RAISE(
            ABORT,
            'Cannot close a period with zero or negative balance.'
        )

    END;


    -- --------------------------------------------------------
    -- 2. EIGHT ALLOCATIONS
    -- --------------------------------------------------------

    SELECT CASE

        WHEN (

            SELECT COUNT(*)

            FROM allocations

            WHERE period_id = NEW.id

        ) != 8

        THEN RAISE(
            ABORT,
            'Exactly eight allocations are required.'
        )

    END;


    -- --------------------------------------------------------
    -- 3. PERCENTAGES = 100%
    -- --------------------------------------------------------

    SELECT CASE

        WHEN (

            SELECT COALESCE(
                SUM(percentage_basis_points), 0
            )

            FROM allocations

            WHERE period_id = NEW.id

        ) != 10000

        THEN RAISE(
            ABORT,
            'Allocation percentages must total exactly 100%.'
        )

    END;


    -- --------------------------------------------------------
    -- 4. ALLOCATION AMOUNTS = FINANCIAL BALANCE
    -- --------------------------------------------------------

    SELECT CASE

        WHEN (

            SELECT COALESCE(
                SUM(allocation_amount), 0
            )

            FROM allocations

            WHERE period_id = NEW.id

        ) != NEW.balance_amount

        THEN RAISE(
            ABORT,
            'Allocation amounts do not match financial balance.'
        )

    END;


    -- --------------------------------------------------------
    -- 5. ALL EIGHT OFFICIAL CATEGORIES
    -- --------------------------------------------------------

    SELECT CASE

        WHEN (

            SELECT COUNT(*)

            FROM allocations a

            INNER JOIN allocation_categories c

                ON c.id = a.category_id

            WHERE a.period_id = NEW.id

              AND c.is_active = 1

              AND a.percentage_basis_points =
                  c.percentage_basis_points

        ) != 8

        THEN RAISE(
            ABORT,
            'All eight official allocation categories are required.'
        )

    END;


    -- --------------------------------------------------------
    -- 6. OFFICIAL CATEGORY CONFIGURATION
    -- --------------------------------------------------------

    SELECT CASE

        WHEN (

            SELECT COUNT(*)

            FROM allocation_categories

            WHERE is_active = 1

        ) != 8

        THEN RAISE(
            ABORT,
            'Exactly eight active official categories are required.'
        )

    END;


    -- --------------------------------------------------------
    -- 7. VERIFY FINANCIAL TOTALS AGAINST TRANSACTIONS
    -- --------------------------------------------------------

    SELECT CASE

        WHEN NEW.total_entries != (

            SELECT COALESCE(SUM(entry_amount), 0)

            FROM transactions

            WHERE period_id = NEW.id

        )

        OR NEW.total_expenses != (

            SELECT COALESCE(SUM(exit_amount), 0)

            FROM transactions

            WHERE period_id = NEW.id

        )

        OR NEW.balance_amount != (

            SELECT COALESCE(
                SUM(entry_amount - exit_amount), 0
            )

            FROM transactions

            WHERE period_id = NEW.id

        )

        THEN RAISE(
            ABORT,
            'Financial totals do not match recorded transactions.'
        )

    END;


    -- --------------------------------------------------------
    -- 8. CLOSING TIMESTAMP
    -- --------------------------------------------------------

    SELECT CASE

        WHEN NEW.closed_at IS NULL

        THEN RAISE(
            ABORT,
            'Financial closing timestamp is required.'
        )

    END;


END;


-- ============================================================
-- 15. FINANCIAL CLOSING PROTECTION
--
-- Prevent invalid status transitions.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS prevent_period_reopening

BEFORE UPDATE OF status ON financial_periods

WHEN OLD.status = 'CLOSED'

 AND NEW.status = 'OPEN'

BEGIN

    SELECT RAISE(
        ABORT,
        'Closed financial periods cannot be reopened.'
    );

END;


-- ============================================================
-- 16. DATABASE INITIALIZATION VALIDATION
--
-- Verify the official allocation configuration.
-- ============================================================

CREATE VIEW IF NOT EXISTS v_allocation_configuration AS

SELECT

    COUNT(*) AS active_categories,

    COALESCE(
        SUM(percentage_basis_points), 0
    ) AS total_basis_points,

    CASE

        WHEN COUNT(*) = 8

         AND SUM(percentage_basis_points) = 10000

        THEN 1

        ELSE 0

    END AS configuration_valid

FROM allocation_categories

WHERE is_active = 1;


-- ============================================================
-- 17. FINANCIAL PERIOD SUMMARY VIEW
-- ============================================================

CREATE VIEW IF NOT EXISTS v_financial_period_summary AS

SELECT

    fp.id AS period_id,

    fp.period_name,

    fp.start_date,

    fp.end_date,

    fp.status,

    fp.currency,

    fp.total_entries,

    fp.total_expenses,

    fp.balance_amount,

    (

        SELECT COUNT(*)

        FROM transactions t

        WHERE t.period_id = fp.id

    ) AS transaction_count,

    (

        SELECT COUNT(*)

        FROM allocations a

        WHERE a.period_id = fp.id

    ) AS allocation_count,

    fp.closed_at,

    fp.created_at

FROM financial_periods fp;


-- ============================================================
-- 18. END OF MALEKESA AGENT DATABASE SCHEMA
-- ============================================================
