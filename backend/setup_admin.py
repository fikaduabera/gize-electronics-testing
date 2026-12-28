r"""
Create the first Gize Electronics Super Administrator.

Run from the project root:
    py backend\setup_admin.py

This is a one-time local setup utility. It does not create public registration.
"""

import getpass
import hashlib
import os
import re
import secrets
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.db import database_transaction, check_database

PBKDF2_ITERATIONS = 600_000

PERMISSIONS = [
    ("dashboard.view", "View dashboard", "dashboard"),
    ("products.view", "View products", "products"),
    ("products.create", "Create products", "products"),
    ("products.update", "Update products", "products"),
    ("products.deactivate", "Deactivate products", "products"),
    ("inventory.view", "View inventory", "inventory"),
    ("inventory.adjust", "Adjust inventory", "inventory"),
    ("orders.view", "View orders", "orders"),
    ("orders.update", "Update orders", "orders"),
    ("payments.view", "View payments", "payments"),
    ("payments.record", "Record payments", "payments"),
    ("payments.verify", "Verify payments", "payments"),
    ("customers.view", "View customers", "customers"),
    ("customers.update", "Update customers", "customers"),
    ("staff.view", "View staff", "staff"),
    ("staff.manage", "Manage staff accounts and roles", "staff"),
    ("reports.view", "View reports", "reports"),
    ("settings.manage", "Manage website settings", "settings"),
    ("backups.manage", "Manage backups and restores", "backups"),
    ("reviews.moderate", "Moderate product reviews", "reviews"),
    ("promotions.manage", "Manage promotions", "promotions"),
]

ROLE_DESCRIPTIONS = {
    "Super Administrator": "Full system access, including staff, security, settings, and backups.",
    "Administrator": "Operational administration excluding super-administrator-only controls.",
    "Sales Employee": "Customer, order, and sales workflow access.",
    "Inventory Employee": "Product and inventory workflow access.",
}

ROLE_PERMISSION_CODES = {
    "Super Administrator": {code for code, _, _ in PERMISSIONS},
    "Administrator": {
        code for code, _, _ in PERMISSIONS
        if code not in {"staff.manage", "settings.manage", "backups.manage"}
    },
    "Sales Employee": {
        "dashboard.view", "products.view", "orders.view", "orders.update",
        "payments.view", "payments.record", "payments.verify",
        "customers.view", "customers.update",
        "reports.view",
    },
    "Inventory Employee": {
        "dashboard.view", "products.view", "products.create", "products.update",
        "products.deactivate", "inventory.view", "inventory.adjust",
    },
}


def hash_password(password, salt=None):
    if salt is None:
        salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def validate_password(password):
    if len(password) < 12:
        return "Use at least 12 characters."
    if not re.search(r"[A-Z]", password):
        return "Include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Include at least one lowercase letter."
    if not re.search(r"[0-9]", password):
        return "Include at least one number."
    if not re.search(r"[^A-Za-z0-9]", password):
        return "Include at least one symbol."
    return None


def prompt_required(label, max_length=80):
    while True:
        value = input(label).strip()
        if value and len(value) <= max_length:
            return value
        print(f"Please enter 1 to {max_length} characters.")


def create_first_super_admin(first_name=None, last_name=None, username=None, password=None):
    database_check = check_database()
    if not database_check["success"]:
        raise RuntimeError("Database checks failed. Run py backend\\test_db.py first.")

    supplied_values = (first_name, last_name, username, password)

    if all(value is None for value in supplied_values):
        print("GIZE ELECTRONICS - FIRST SUPER ADMINISTRATOR")
        print("This creates the first staff account. Password input is hidden.")
        print("Choose a unique username and keep the password private.\n")

        first_name = prompt_required("First name: ")
        last_name = prompt_required("Last name: ")
        username = prompt_required("Username (letters, numbers, dot, underscore, hyphen): ", 40)

        if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", username):
            raise ValueError("Username must be 3-40 characters and use only letters, numbers, dot, underscore, or hyphen.")

        while True:
            password = getpass.getpass("New password (minimum 12 characters): ")
            problem = validate_password(password)
            if problem:
                print(problem)
                continue
            confirmation = getpass.getpass("Confirm password: ")
            if password != confirmation:
                print("Passwords do not match. Try again.")
                continue
            break
    else:
        if any(value is None for value in supplied_values):
            raise ValueError("All four administrator details must be supplied.")

        first_name = first_name.strip()
        last_name = last_name.strip()
        username = username.strip()

        if not first_name or len(first_name) > 80:
            raise ValueError("First name must contain 1-80 characters.")
        if not last_name or len(last_name) > 80:
            raise ValueError("Last name must contain 1-80 characters.")
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", username):
            raise ValueError("Username must be 3-40 characters and use only letters, numbers, dot, underscore, or hyphen.")

        problem = validate_password(password)
        if problem:
            raise ValueError(problem)

    password_hash = hash_password(password)

    with database_transaction() as db:
        existing = db.execute(
            """
            SELECT COUNT(*)
            FROM staff s
            JOIN staff_roles sr ON sr.staff_id = s.staff_id
            JOIN roles r ON r.role_id = sr.role_id
            WHERE r.role_name = 'Super Administrator'
              AND sr.revoked_at IS NULL
            """
        ).fetchone()[0]
        if existing:
            raise RuntimeError(
                "A Super Administrator already exists. "
                "For security, this setup utility cannot create another first administrator."
            )

        for role_name, description in ROLE_DESCRIPTIONS.items():
            db.execute(
                """
                INSERT OR IGNORE INTO roles (role_name, description, is_system_role)
                VALUES (?, ?, 1)
                """,
                (role_name, description),
            )

        for code, name, module in PERMISSIONS:
            db.execute(
                """
                INSERT OR IGNORE INTO permissions
                    (permission_code, permission_name, module)
                VALUES (?, ?, ?)
                """,
                (code, name, module),
            )

        role_ids = {
            row["role_name"]: row["role_id"]
            for row in db.execute(
                "SELECT role_id, role_name FROM roles"
            ).fetchall()
        }
        permission_ids = {
            row["permission_code"]: row["permission_id"]
            for row in db.execute(
                "SELECT permission_id, permission_code FROM permissions"
            ).fetchall()
        }

        for role_name, codes in ROLE_PERMISSION_CODES.items():
            role_id = role_ids[role_name]
            for code in codes:
                db.execute(
                    """
                    INSERT OR IGNORE INTO role_permissions (role_id, permission_id)
                    VALUES (?, ?)
                    """,
                    (role_id, permission_ids[code]),
                )

        cursor = db.execute(
            """
            INSERT INTO staff (first_name, last_name, username, password_hash, account_status)
            VALUES (?, ?, ?, ?, 'active')
            """,
            (first_name, last_name, username, password_hash),
        )
        staff_id = cursor.lastrowid
        super_role_id = role_ids["Super Administrator"]

        db.execute(
            """
            INSERT INTO staff_roles (staff_id, role_id, assigned_by)
            VALUES (?, ?, NULL)
            """,
            (staff_id, super_role_id),
        )
        db.execute(
            """
            INSERT INTO audit_logs (staff_id, action, module, record_id, new_values)
            VALUES (?, 'initial_super_administrator_created', 'staff', ?, ?)
            """,
            (staff_id, staff_id, '{"role":"Super Administrator"}'),
        )

    return staff_id, username


def main():
    try:
        staff_id, username = create_first_super_admin()
    except KeyboardInterrupt:
        print("\nSetup cancelled.")
        return 1
    except Exception as error:
        print(f"\nSETUP FAILED: {error}", file=sys.stderr)
        return 1

    print("\nSUCCESS: First Super Administrator created.")
    print(f"Staff ID: {staff_id}")
    print(f"Username: {username}")
    print("Password: not displayed or stored in plain text.")
    print("Keep your password private. Do not share it in chat.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
