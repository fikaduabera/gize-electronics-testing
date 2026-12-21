"""Staff authentication and server-side session management for Gize Electronics."""
from __future__ import annotations
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie

from backend.db import database_connection, database_transaction

SESSION_COOKIE = "gize_admin_session"
SESSION_HOURS = 8
PBKDF2_MAX_ITERATIONS = 2_000_000
LOGIN_WINDOW_SECONDS = 900
LOGIN_MAX_ATTEMPTS = 5
_login_attempts = {}

def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations_text, salt_hex, digest_hex = stored.split("$", 3)
        iterations = int(iterations_text)
        if scheme != "pbkdf2_sha256" or not (100_000 <= iterations <= PBKDF2_MAX_ITERATIONS):
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, AttributeError):
        return False

def _attempt_state(ip):
    now = time.monotonic()
    attempts = [t for t in _login_attempts.get(ip, []) if now - t < LOGIN_WINDOW_SECONDS]
    _login_attempts[ip] = attempts
    return attempts

def authenticate(username: str, password: str, ip: str, user_agent: str):
    if not isinstance(username, str) or not isinstance(password, str):
        return None, "invalid"
    username = username.strip()
    if not username or len(username) > 40 or not password or len(password) > 1024:
        return None, "invalid"
    attempts = _attempt_state(ip)
    if len(attempts) >= LOGIN_MAX_ATTEMPTS:
        return None, "rate_limited"

    with database_connection() as db:
        staff = db.execute(
            """SELECT staff_id, first_name, last_name, username, password_hash, account_status
               FROM staff WHERE username = ? COLLATE NOCASE""", (username,)
        ).fetchone()

    valid = bool(staff and staff["account_status"] == "active"
                 and verify_password(password, staff["password_hash"]))
    if not valid:
        attempts.append(time.monotonic())
        return None, "invalid"

    _login_attempts.pop(ip, None)
    raw_token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
    now = utc_now()
    expires = (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    with database_transaction() as db:
        db.execute(
            """INSERT INTO staff_sessions
               (staff_id, token_hash, created_at, expires_at, last_seen_at, user_agent, ip_address)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (staff["staff_id"], token_hash, now, expires, now, (user_agent or "")[:300], ip[:64])
        )
        db.execute("UPDATE staff SET last_login = ?, updated_at = ? WHERE staff_id = ?",
                   (now, now, staff["staff_id"]))
        db.execute(
            """INSERT INTO audit_logs (staff_id, action, module, record_id, new_values, ip_address)
               VALUES (?, 'staff_login', 'security', ?, ?, ?)""",
            (staff["staff_id"], staff["staff_id"], json.dumps({"username": staff["username"]}), ip[:64])
        )

    return {
        "token": raw_token,
        "staff_id": staff["staff_id"],
        "first_name": staff["first_name"],
        "last_name": staff["last_name"],
        "username": staff["username"],
        "expires_at": expires,
    }, "ok"

def _load_staff_session(raw_token):
    if not raw_token or len(raw_token) > 256:
        return None
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = utc_now()
    with database_transaction() as db:
        row = db.execute(
            """SELECT ss.session_id, ss.staff_id, ss.expires_at, s.first_name, s.last_name,
                      s.username, s.account_status
               FROM staff_sessions ss JOIN staff s ON s.staff_id=ss.staff_id
               WHERE ss.token_hash=? AND ss.revoked_at IS NULL AND ss.expires_at > ?""",
            (token_hash, now)
        ).fetchone()
        if not row or row["account_status"] != "active":
            return None
        db.execute("UPDATE staff_sessions SET last_seen_at=? WHERE session_id=?", (now, row["session_id"]))
        roles = db.execute(
            """SELECT r.role_name FROM staff_roles sr JOIN roles r ON r.role_id=sr.role_id
               WHERE sr.staff_id=? AND sr.revoked_at IS NULL ORDER BY r.role_name""",
            (row["staff_id"],)
        ).fetchall()
        permissions = db.execute(
            """SELECT DISTINCT p.permission_code FROM staff_roles sr
               JOIN role_permissions rp ON rp.role_id=sr.role_id
               JOIN permissions p ON p.permission_id=rp.permission_id
               WHERE sr.staff_id=? AND sr.revoked_at IS NULL ORDER BY p.permission_code""",
            (row["staff_id"],)
        ).fetchall()
    return {
        "staff_id": row["staff_id"], "first_name": row["first_name"],
        "last_name": row["last_name"], "username": row["username"],
        "roles": [x["role_name"] for x in roles],
        "permissions": [x["permission_code"] for x in permissions],
        "expires_at": row["expires_at"],
    }

def get_current_staff(raw_token):
    return _load_staff_session(raw_token)

def revoke_session(raw_token, ip=""):
    if not raw_token:
        return
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = utc_now()
    with database_transaction() as db:
        row = db.execute(
            "SELECT session_id, staff_id FROM staff_sessions WHERE token_hash=? AND revoked_at IS NULL",
            (token_hash,)
        ).fetchone()
        if row:
            db.execute("UPDATE staff_sessions SET revoked_at=? WHERE session_id=?", (now, row["session_id"]))
            db.execute(
                """INSERT INTO audit_logs (staff_id, action, module, record_id, ip_address)
                   VALUES (?, 'staff_logout', 'security', ?, ?)""",
                (row["staff_id"], row["staff_id"], (ip or "")[:64])
            )

def parse_session_cookie(cookie_header):
    try:
        cookie = SimpleCookie()
        cookie.load(cookie_header or "")
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else None
    except Exception:
        return None
