"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Database Connection

File:
    app/database/connection.py

Description:
    SQLite connection, schema initialization, and transaction
    management for the Rice Mill Financial Management System.

Database:
    Malekesa, Democratic Republic of Congo

Responsibilities:
    1. Create the database directory automatically.
    2. Open consistently configured SQLite connections.
    3. Enforce foreign-key constraints.
    4. Enable WAL journal mode during initialization.
    5. Initialize schema.sql atomically.
    6. Provide safe commit / rollback transaction handling.
    7. Test database connectivity and configuration.

Important:
    This module does not contain financial business rules.
    Tables, constraints, indexes, views, and triggers are
    defined in schema.sql.

    This initializer is suitable for a new database and for
    re-running the current idempotent schema. It is NOT a
    migration engine for an older database schema. Back up
    existing financial data and create an explicit migration
    before changing an already-used database structure.

============================================================
"""

import sqlite3

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config.settings import CONFIG, DEFAULT_CURRENCY, EXPECTED_ALLOCATION_COUNT


# ============================================================
# 1. DATABASE CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[2]

DATABASE_DIR = BASE_DIR / "data"
DATABASE_PATH = DATABASE_DIR / "malekesa.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

DATABASE_TIMEOUT = 30
DATABASE_BUSY_TIMEOUT = 30000


# ============================================================
# 2. DATABASE CONNECTION
# ============================================================

def get_connection() -> sqlite3.Connection:
    """
    Return a configured SQLite connection.

    The database directory and database file are created
    automatically when they do not already exist.

    Connection configuration:
        - isolation_level=None: SQLite autocommit mode.
        - sqlite3.Row: rows support column-name access.
        - foreign_keys=ON: enforce declared foreign keys.
        - busy_timeout: wait for a locked database.

    WAL mode is enabled by initialize_database().
    """

    DATABASE_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        str(DATABASE_PATH),
        timeout=DATABASE_TIMEOUT,
        isolation_level=None,
    )

    try:
        connection.row_factory = sqlite3.Row

        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(
            f"PRAGMA busy_timeout = {int(DATABASE_BUSY_TIMEOUT)}"
        )

        # Fail early if SQLite did not enable foreign-key checks.
        foreign_keys_enabled = connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]

        if foreign_keys_enabled != 1:
            raise sqlite3.DatabaseError(
                "SQLite foreign-key enforcement could not be enabled."
            )

        return connection

    except Exception:
        connection.close()
        raise


# ============================================================
# 3. DATABASE INITIALIZATION
# ============================================================

def initialize_database() -> None:
    """
    Initialize the database using app/database/schema.sql.

    The schema is executed inside BEGIN IMMEDIATE / COMMIT so
    that schema creation and seed data are applied atomically.

    Safe to call repeatedly when using the current schema,
    which uses CREATE TABLE / VIEW / INDEX IF NOT EXISTS and
    conflict-safe category seeding.

    Raises:
        FileNotFoundError: schema.sql does not exist.
        sqlite3.Error: SQLite initialization failed.
    """

    if not SCHEMA_PATH.is_file():
        raise FileNotFoundError(
            f"Database schema not found: {SCHEMA_PATH}"
        )

    # Read before opening a transaction, so file errors cannot
    # leave a database transaction open.
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8").strip()

    if not schema_sql:
        raise sqlite3.DatabaseError(
            f"Database schema is empty: {SCHEMA_PATH}"
        )

    connection = get_connection()

    try:
        # Journal mode is a database-level setting and must be
        # configured outside the schema transaction.
        journal_mode = connection.execute(
            "PRAGMA journal_mode = WAL"
        ).fetchone()[0]

        if str(journal_mode).lower() != "wal":
            raise sqlite3.DatabaseError(
                "Unable to enable SQLite WAL journal mode. "
                f"SQLite returned: {journal_mode!r}"
            )

        # executescript() runs the explicit transaction supplied
        # here. Foreign keys are already enabled by get_connection().
        # Only the validated currency code and integer count enter SQL.
        schema_sql = schema_sql.format(
            currency=DEFAULT_CURRENCY, category_count=EXPECTED_ALLOCATION_COUNT
        )
        connection.executescript("BEGIN IMMEDIATE;\n" + schema_sql)
        categories = CONFIG["categories"]
        existing = connection.execute(
            "SELECT name, percentage_basis_points FROM allocation_categories ORDER BY id"
        ).fetchall()
        if existing:
            expected = [(c["name"], c["percentage_basis_points"]) for c in categories]
            if [tuple(row) for row in existing] != expected:
                raise ValueError("Category settings changed. Use a new database or migrate first.")
        else:
            connection.executemany(
                "INSERT INTO allocation_categories (name, percentage_basis_points, description) "
                "VALUES (?, ?, ?)",
                [(c["name"], c["percentage_basis_points"], c.get("description", ""))
                 for c in categories],
            )
        connection.commit()

    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise

    finally:
        connection.close()


# ============================================================
# 4. SAFE TRANSACTION MANAGEMENT
# ============================================================

@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """
    Provide one atomic write transaction.

    Usage:
        with transaction() as conn:
            conn.execute(
                "INSERT INTO ... VALUES (...)",
                (...,),
            )

    BEGIN IMMEDIATE reserves the write transaction before
    financial changes are made. Successful blocks commit;
    exceptions trigger rollback. The connection always closes.

    Do not call conn.commit(), conn.rollback(), or start another
    transaction manually inside this context manager.
    """

    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")

        yield connection

        connection.commit()

    except BaseException:
        # BaseException also ensures rollback for interruptions
        # such as KeyboardInterrupt, before the exception propagates.
        if connection.in_transaction:
            connection.rollback()
        raise

    finally:
        connection.close()


# ============================================================
# 5. DATABASE CONNECTION TEST
# ============================================================

def test_connection() -> bool:
    """
    Check database accessibility and essential SQLite settings.

    Returns:
        True: connection and required settings are healthy.
        False: SQLite could not open or inspect the database.
    """

    connection = None

    try:
        connection = get_connection()

        sqlite_version = connection.execute(
            "SELECT sqlite_version()"
        ).fetchone()[0]

        foreign_keys_enabled = connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]

        journal_mode = connection.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0]

        healthy = (
            foreign_keys_enabled == 1
            and str(journal_mode).lower() == "wal"
        )

        print("\n===================================")
        print("MALEKESA AGENT DATABASE TEST")
        print("===================================")
        print("DATABASE CONNECTION:", "SUCCESS" if healthy else "CHECK FAILED")
        print(f"SQLite Version: {sqlite_version}")
        print(f"Database Path: {DATABASE_PATH}")
        print(
            "Foreign Keys:",
            "ENABLED" if foreign_keys_enabled == 1 else "DISABLED",
        )
        print(f"Journal Mode: {str(journal_mode).upper()}")
        print("===================================\n")

        return healthy

    except sqlite3.Error as error:
        print(f"DATABASE CONNECTION FAILED: {error}")
        return False

    finally:
        if connection is not None:
            connection.close()


# ============================================================
# 6. DATABASE PATH ACCESSOR
# ============================================================

def get_database_path() -> Path:
    """Return the configured absolute database path."""
    return DATABASE_PATH


# ============================================================
# END OF MALEKESA AGENT DATABASE MODULE
# ============================================================
