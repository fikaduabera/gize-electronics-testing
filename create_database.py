#!/usr/bin/env python3
"""Create and verify the Gize Electronics SQLite database.

Place this file in the project root. The schema may be located at:
  - database/01_schema.sql (recommended), or
  - 01_schema.sql beside this script.

The database is created beside the schema file. Existing databases are never
overwritten.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

EXPECTED_TABLE_COUNT = 46
SCHEMA_NAME = "01_schema.sql"
DATABASE_NAME = "gize_electronics.db"


def locate_schema() -> Path:
    """Find the approved SQL schema without relying on the current directory."""
    script_dir = Path(__file__).resolve().parent
    candidates = [
        script_dir / "database" / SCHEMA_NAME,
        script_dir / SCHEMA_NAME,
        Path.cwd() / "database" / SCHEMA_NAME,
        Path.cwd() / SCHEMA_NAME,
    ]

    checked = []
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate not in checked:
            checked.append(candidate)
            if candidate.is_file():
                return candidate

    locations = "\n".join(f"  - {path}" for path in checked)
    raise FileNotFoundError(
        f"Could not find {SCHEMA_NAME}. Checked:\n{locations}\n"
        "Put the SQL file in the project's database folder."
    )


def create_database(schema_path: Path) -> Path:
    configured_path = os.environ.get("GIZE_DB_PATH")
    database_path = (
        Path(configured_path).expanduser().resolve()
        if configured_path
        else (schema_path.parent / DATABASE_NAME).resolve()
    )
    database_path.parent.mkdir(parents=True, exist_ok=True)

    # Reserve the filename exclusively. This prevents accidentally replacing
    # an existing database, including one created between checks.
    try:
        file_descriptor = os.open(
            database_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    except FileExistsError:
        raise FileExistsError(
            f"Refusing to overwrite an existing database:\n{database_path}\n"
            "If this database is important, keep it. Do not delete it unless "
            "you have confirmed that you no longer need it."
        )

    os.close(file_descriptor)
    connection = None

    try:
        sql = schema_path.read_text(encoding="utf-8-sig")
        if not sql.strip():
            raise ValueError(f"The schema file is empty: {schema_path}")

        connection = sqlite3.connect(database_path)
        connection.execute("PRAGMA foreign_keys = ON")

        foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]
        if foreign_keys != 1:
            raise RuntimeError("SQLite foreign-key enforcement could not be enabled.")

        # The supplied schema contains its own BEGIN TRANSACTION / COMMIT.
        connection.executescript(sql)

        tables = connection.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            """
        ).fetchone()[0]

        if tables != EXPECTED_TABLE_COUNT:
            raise RuntimeError(
                f"Schema verification failed: expected {EXPECTED_TABLE_COUNT} "
                f"tables, but found {tables}."
            )

        integrity_result = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity_result != "ok":
            raise RuntimeError(f"Database integrity check failed: {integrity_result}")

        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            preview = foreign_key_errors[:5]
            raise RuntimeError(
                f"Foreign-key consistency check found {len(foreign_key_errors)} "
                f"problem(s). First result(s): {preview}"
            )

        return database_path

    except Exception:
        if connection is not None:
            connection.close()
            connection = None
        # Remove only the new database file created by this run.
        try:
            database_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    finally:
        if connection is not None:
            connection.close()


def main() -> int:
    try:
        schema_path = locate_schema()
        database_path = create_database(schema_path)
        print("\nSUCCESS: Gize Electronics database created and verified.")
        print(f"Schema:   {schema_path}")
        print(f"Database: {database_path}")
        print(f"Tables:   {EXPECTED_TABLE_COUNT}")
        print("Integrity check: OK")
        print("Foreign-key check: OK")
        return 0
    except Exception as error:
        print(f"\nERROR: {error}", file=sys.stderr)
        print("No existing database was overwritten.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
