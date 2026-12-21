"""
Gize Electronics - SQLite database access layer.

Place this folder in the Gize_Electronics project root:
    Gize_Electronics/
        backend/
            __init__.py
            db.py
            test_db.py
        database/
            01_schema.sql
            gize_electronics.db

This module uses only Python's standard library.
"""

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "database" / "gize_electronics.db"
EXPECTED_TABLE_COUNT = 46


def get_database_path():
    """Return the database path, allowing an optional environment override."""
    override = os.environ.get("GIZE_DB_PATH")
    if override:
        return Path(override).expanduser().resolve()
    return DEFAULT_DATABASE_PATH


def get_connection():
    """
    Open a configured SQLite connection.

    Foreign-key enforcement is enabled on every connection, not just once
    during database creation.
    """
    database_path = get_database_path()

    if not database_path.is_file():
        raise FileNotFoundError(
            "Gize Electronics database was not found at: "
            f"{database_path}\n"
            "First run create_database.py from the project root."
        )

    connection = sqlite3.connect(
        str(database_path),
        timeout=30,
        isolation_level="DEFERRED",
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")

    foreign_keys_enabled = connection.execute(
        "PRAGMA foreign_keys"
    ).fetchone()[0]

    if foreign_keys_enabled != 1:
        connection.close()
        raise RuntimeError("SQLite foreign-key enforcement could not be enabled.")

    return connection


@contextmanager
def database_transaction():
    """
    Provide a connection that commits on success and rolls back on error.

    Example:
        with database_transaction() as connection:
            connection.execute(
                "UPDATE inventory SET quantity_on_hand = ? WHERE product_id = ?",
                (10, 1),
            )
    """
    connection = get_connection()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@contextmanager
def database_connection():
    """Provide a read/use connection that is always closed afterwards."""
    connection = get_connection()
    try:
        yield connection
    finally:
        connection.close()


def check_database():
    """
    Check the database file, expected table count, SQLite integrity,
    and foreign-key consistency. Returns a result dictionary.
    """
    with database_connection() as connection:
        tables = connection.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            """
        ).fetchone()[0]

        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

    result = {
        "database_path": str(get_database_path()),
        "table_count": tables,
        "expected_table_count": EXPECTED_TABLE_COUNT,
        "table_count_ok": tables == EXPECTED_TABLE_COUNT,
        "integrity_check": integrity,
        "integrity_ok": integrity == "ok",
        "foreign_key_error_count": len(foreign_key_errors),
        "foreign_keys_ok": len(foreign_key_errors) == 0,
    }
    result["success"] = (
        result["table_count_ok"]
        and result["integrity_ok"]
        and result["foreign_keys_ok"]
    )
    return result
