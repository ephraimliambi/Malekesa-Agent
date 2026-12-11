
-- ============================================================
-- MALEKESA AGENT
-- Database: Rice Mill Financial Management System
-- Location: Malekesa, Democratic Republic of Congo
-- File: app/database/schema.sql
-- Database Engine: SQLite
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
-- 2. FINANCIAL TRANSACTIONS
--
-- CDF: stored in whole francs.
-- USD: stored in cents.
--
-- Balance = Entry - Exit
-- ============================================================

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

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

    balance_amount INTEGER NOT NULL,

    currency TEXT NOT NULL DEFAULT 'CDF'
        CHECK (currency IN ('CDF', 'USD')),

    reference TEXT UNIQUE,

    recorded_by TEXT,

    notes TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CHECK (
        entry_amount > 0 OR exit_amount > 0
    ),

    CHECK (
        balance_amount = entry_amount - exit_amount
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
    )
);


-- ============================================================
-- 3. FINANCIAL ALLOCATIONS
-- ============================================================

CREATE TABLE IF NOT EXISTS allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    transaction_id INTEGER NOT NULL,

    category_id INTEGER NOT NULL,

    percentage_basis_points INTEGER NOT NULL
        CHECK (
            percentage_basis_points >= 0
            AND percentage_basis_points <= 10000
        ),

    allocation_amount INTEGER NOT NULL
        CHECK (allocation_amount >= 0),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (transaction_id)
        REFERENCES transactions(id)
        ON DELETE RESTRICT,

    FOREIGN KEY (category_id)
        REFERENCES allocation_categories(id)
        ON DELETE RESTRICT,

    UNIQUE (transaction_id, category_id)
);


-- ============================================================
-- 4. DATABASE INDEXES
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_transactions_date
ON transactions(transaction_date);

CREATE INDEX IF NOT EXISTS idx_transactions_type
ON transactions(transaction_type);

CREATE INDEX IF NOT EXISTS idx_transactions_created
ON transactions(created_at);

CREATE INDEX IF NOT EXISTS idx_allocations_transaction
ON allocations(transaction_id);

CREATE INDEX IF NOT EXISTS idx_allocations_category
ON allocations(category_id);


-- ============================================================
-- 5. OFFICIAL ALLOCATION CONFIGURATION
-- TOTAL = 100%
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
-- 6. ALLOCATION TOTAL VALIDATION TRIGGER
--
-- Prevents allocation insertion if active percentages
-- do not total exactly 100%.
--
-- 10000 basis points = 100%.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS validate_allocation_total
BEFORE INSERT ON allocations
BEGIN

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
            'Financial allocation percentages must total 100%.'
        )

    END;

END;


-- ============================================================
-- 7. ALLOCATION CATEGORY COUNT VALIDATION
-- Requires exactly eight active categories.
-- ============================================================

CREATE TRIGGER IF NOT EXISTS validate_allocation_count
BEFORE INSERT ON allocations
BEGIN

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

END;


-- ============================================================
-- END OF MALEKESA AGENT DATABASE SCHEMA
-- ============================================================
