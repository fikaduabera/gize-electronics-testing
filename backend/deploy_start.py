"""Safe startup and first-administrator initialization for deployment."""

import argparse
import os
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from create_database import create_database, locate_schema
from backend.db import (
    check_database,
    database_connection,
    get_database_path,
)
from backend.setup_admin import create_first_super_admin


ADMIN_ENV_VARS = (
    "GIZE_ADMIN_FIRST_NAME",
    "GIZE_ADMIN_LAST_NAME",
    "GIZE_ADMIN_USERNAME",
    "GIZE_ADMIN_PASSWORD",
)


def has_super_administrator():
    with database_connection() as db:
        count = db.execute(
            """
            SELECT COUNT(*)
            FROM staff s
            JOIN staff_roles sr ON sr.staff_id = s.staff_id
            JOIN roles r ON r.role_id = sr.role_id
            WHERE r.role_name = 'Super Administrator'
              AND sr.revoked_at IS NULL
            """
        ).fetchone()[0]

    return count > 0


def initialize_deployment():
    database_path = get_database_path()

    print("GIZE ELECTRONICS - DEPLOYMENT INITIALIZATION")
    print(f"Database location: {database_path}")

    if not database_path.is_file():
        print("Database not found. Creating a fresh database...")
        schema_path = locate_schema()
        created_path = create_database(schema_path)
        print(f"Database created: {created_path}")
    else:
        print("Existing database found. It will not be replaced.")

    result = check_database()
    if not result["success"]:
        raise RuntimeError(
            "Database validation failed. Startup has been stopped. "
            f"Tables: {result['table_count']}/"
            f"{result['expected_table_count']}; "
            f"integrity: {result['integrity_check']}; "
            f"foreign-key errors: {result['foreign_key_error_count']}."
        )

    print("Database validation: OK")

    if has_super_administrator():
        print("Super Administrator already exists. No new account created.")
        for key in ADMIN_ENV_VARS:
            os.environ.pop(key, None)
        return

    credentials = {
        key: os.environ.get(key)
        for key in ADMIN_ENV_VARS
    }

    for key in ADMIN_ENV_VARS:
        os.environ.pop(key, None)

    if any(not value for value in credentials.values()):
        raise RuntimeError(
            "No Super Administrator exists. Set all four deployment "
            "administrator environment variables before starting the service."
        )

    print("No Super Administrator found. Creating the initial account...")

    create_first_super_admin(
        first_name=credentials["GIZE_ADMIN_FIRST_NAME"],
        last_name=credentials["GIZE_ADMIN_LAST_NAME"],
        username=credentials["GIZE_ADMIN_USERNAME"],
        password=credentials["GIZE_ADMIN_PASSWORD"],
    )

    if not has_super_administrator():
        raise RuntimeError(
            "Administrator creation could not be verified."
        )

    print("Initial Super Administrator created and verified.")


def main():
    parser = argparse.ArgumentParser(
        description="Initialize and start Gize Electronics."
    )
    parser.add_argument(
        "--initialize-only",
        action="store_true",
        help="Initialize and verify the database without starting the server.",
    )
    args = parser.parse_args()

    try:
        initialize_deployment()
    except Exception as error:
        print(
            f"DEPLOYMENT INITIALIZATION FAILED: {error}",
            file=sys.stderr,
        )
        return 1

    if args.initialize_only:
        print("SUCCESS: Deployment initialization completed.")
        return 0

    from backend.server import main as server_main
    return server_main()


if __name__ == "__main__":
    raise SystemExit(main())