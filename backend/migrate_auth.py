"""Add the staff session table without changing or deleting existing records."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.db import database_transaction, get_database_path, check_database

def migrate():
    with database_transaction() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS staff_sessions (
                session_id INTEGER PRIMARY KEY,
                staff_id INTEGER NOT NULL REFERENCES staff(staff_id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                revoked_at TEXT,
                user_agent TEXT,
                ip_address TEXT,
                CHECK (expires_at > created_at)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS ix_staff_sessions_staff ON staff_sessions(staff_id, expires_at)")
        db.execute("CREATE INDEX IF NOT EXISTS ix_staff_sessions_expiry ON staff_sessions(expires_at)")
    result = check_database()
    if not result["success"]:
        raise RuntimeError(f"Database verification failed after migration: {result}")
    return result

if __name__ == "__main__":
    try:
        result = migrate()
        print("SUCCESS: Staff authentication migration completed.")
        print(f"Database: {get_database_path()}")
        print(f"Tables: {result['table_count']} (expected {result['expected_table_count']})")
        print(f"Integrity check: {result['integrity_check']}")
        print(f"Foreign-key errors: {result['foreign_key_error_count']}")
    except Exception as exc:
        print(f"MIGRATION FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
