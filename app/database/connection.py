"""
============================================================
MALEKESA AGENT
============================================================

Module:
    Database Connection

Description:
    SQLite database connection and transaction management.

Database:
    Rice Mill Financial Management System

Location:
    Malekesa, Democratic Republic of Congo

Database Engine:
    SQLite

Features:
    1. Automatic database creation.
    2. SQLite connection management.
    3. Foreign key enforcement.
    4. WAL journal mode.
    5. Database schema initialization.
    6. Atomic database initialization.
    7. Safe transaction management.
    8. Automatic commit and rollback.
    9. Database connection testing.

============================================================
"""

import sqlite3

from pathlib import Path
from contextlib import contextmanager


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

def get_connection():
    """
    Establish a connection to the SQLite database.

    Automatically creates the database directory
    and database file when they do not exist.

    Configuration:
        - Autocommit mode.
        - Foreign key enforcement.
        - WAL journal mode.
        - 30-second busy timeout.

    Returns:
        sqlite3.Connection: Configured database connection.
    """

    DATABASE_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=DATABASE_TIMEOUT,
        isolation_level=None
    )

    try:

        # Return rows as dictionary-like objects
        connection.row_factory = sqlite3.Row

        # Enable foreign key constraints
        connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        # Configure database lock waiting time
        connection.execute(
            f"PRAGMA busy_timeout = {DATABASE_BUSY_TIMEOUT}"
        )

        return connection

    except Exception:

        connection.close()

        raise


# ============================================================
# 3. DATABASE INITIALIZATION
# ============================================================

def initialize_database():
    """
    Initialize the MALEKESA AGENT database.

    Responsibilities:
        - Verify schema.sql exists.
        - Create database automatically.
        - Configure WAL journal mode.
        - Execute database schema.
        - Create tables, indexes and triggers.
        - Insert official allocation categories.
        - Ensure atomic initialization.

    Raises:
        FileNotFoundError: If schema.sql is missing.
        sqlite3.Error: If database initialization fails.
    """

    if not SCHEMA_PATH.exists():

        raise FileNotFoundError(
            f"Database schema not found: {SCHEMA_PATH}"
        )

    connection = get_connection()

    try:

        # Configure WAL mode once during initialization.
        # WAL allows concurrent readers while a writer operates.

        journal_mode = connection.execute(
            "PRAGMA journal_mode = WAL"
        ).fetchone()[0]

        if journal_mode.lower() != "wal":

            raise sqlite3.DatabaseError(
                "Unable to enable SQLite WAL journal mode."
            )

        # Read database schema
        schema = SCHEMA_PATH.read_text(
            encoding="utf-8"
        )

        # Execute schema inside an atomic transaction.
        # If any statement fails, all changes are rolled back.

        connection.executescript(
            "BEGIN IMMEDIATE;\n"
            + schema
            + "\nCOMMIT;"
        )

        print(
            "MALEKESA AGENT DATABASE INITIALIZED SUCCESSFULLY."
        )

        print(f"Database: {DATABASE_PATH}")

        print(f"Journal Mode: {journal_mode.upper()}")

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
def transaction():
    """
    Manage database transactions safely.

    Automatically:
        - Opens a database connection.
        - Begins an explicit transaction.
        - Commits successful operations.
        - Rolls back failed operations.
        - Closes the connection.

    BEGIN IMMEDIATE reserves the write transaction
    before financial operations begin.

    Usage:

        with transaction() as conn:

            conn.execute(
                "INSERT INTO transactions (...) VALUES (...)"
            )

    """

    connection = get_connection()

    try:

        # Begin explicit write transaction
        connection.execute("BEGIN IMMEDIATE")

        # Execute database operations
        yield connection

        # Commit successful operations
        connection.commit()

    except Exception:

        # Roll back only if a transaction is active
        if connection.in_transaction:

            connection.rollback()

        raise

    finally:

        # Always release database connection
        connection.close()


# ============================================================
# 5. DATABASE CONNECTION TEST
# ============================================================

def test_connection():
    """
    Verify that the SQLite database connection works.

    Tests:
        - Database accessibility.
        - SQLite version.
        - Database file location.
        - Foreign key enforcement.
        - Journal mode.

    Returns:
        bool: True if connection succeeds, otherwise False.
    """

    connection = None

    try:

        connection = get_connection()

        # Verify SQLite version
        version = connection.execute(
            "SELECT sqlite_version()"
        ).fetchone()

        # Verify foreign key enforcement
        foreign_keys = connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]

        # Verify journal mode
        journal_mode = connection.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0]

        print("\n===================================")
        print("MALEKESA AGENT DATABASE TEST")
        print("===================================")

        print("DATABASE CONNECTION: SUCCESS")

        print(f"SQLite Version: {version[0]}")

        print(f"Database Path: {DATABASE_PATH}")

        print(
            f"Foreign Keys: {'ENABLED' if foreign_keys else 'DISABLED'}"
        )

        print(f"Journal Mode: {journal_mode.upper()}")

        print("===================================\n")

        return True

    except sqlite3.Error as error:

        print(
            f"DATABASE CONNECTION FAILED: {error}"
        )

        return False

    finally:

        if connection is not None:

            connection.close()


# ============================================================
# 6. DATABASE PATH ACCESSOR
# ============================================================

def get_database_path():
    """
    Return the absolute path of the SQLite database.

    Returns:
        Path: Database file location.
    """

    return DATABASE_PATH


# ============================================================
# END OF MALEKESA AGENT DATABASE MODULE
# ============================================================