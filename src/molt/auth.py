"""Console authentication, users, menus and steward chat storage (1.1.0).

Passwords are stored as PBKDF2-HMAC-SHA256 hashes with per-user random salts; sessions are opaque
random tokens stored in the Ledger with an expiry. Every helper opens its own Ledger connection so
it is safe to call from FastAPI's threadpool.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from typing import Any

from .ledger import Ledger, utcnow

AUTH_SCHEMA_VERSION = 1
COOKIE_NAME = "molt_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600
PBKDF2_ITERATIONS = 120_000
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"
USER_ROLES = ("admin", "operator", "viewer")

# Main navigation in the order requested for 1.1.0 (ops stays available at the end).
DEFAULT_MENUS: tuple[tuple[str, str, str, str], ...] = (
    ("workshop", "/workshop", "工坊", "Workshop"),
    ("events", "/events", "事件", "Events"),
    ("settings", "/settings", "设置", "Settings"),
    ("ops", "/ops", "运行状态", "Ops"),
)

# Menus that lived at the top level before the workshop refactor (1.6.0).
# They now live as tabs inside /w/<workspace>/<tab> and are disabled on upgrade.
RETIRED_MENU_KEYS: tuple[str, ...] = (
    "overview",
    "seed",
    "sources",
    "roles",
    "requirements",
    "features",
    "knowledge",
    "tasks",
    "versions",
    "nova",
)


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt, expected = str(stored).split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        ).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def _user_public(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "username": str(row["username"]),
        "role": str(row["role"]),
        "display_name": str(row["display_name"] or row["username"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def ensure_defaults(led: Ledger, *, admin_password: str | None = None) -> None:
    """Create the initial admin account and default menus once (idempotent)."""
    count = int(led.rows("SELECT COUNT(*) AS n FROM users")[0]["n"] or 0)
    if count == 0:
        initial_password = admin_password or os.environ.get("MOLT_ADMIN_PASSWORD") or DEFAULT_ADMIN_PASSWORD
        now = utcnow()
        led.conn.execute(
            "INSERT INTO users(username, password_hash, role, display_name, created_at, updated_at) "
            "VALUES (?, ?, 'admin', 'Administrator', ?, ?)",
            (DEFAULT_ADMIN_USERNAME, hash_password(initial_password), now, now),
        )
        led.conn.commit()
        led.audit("system", "admin_bootstrapped", f"user:{DEFAULT_ADMIN_USERNAME}", {"role": "admin"})
    existing = {row["menu_key"] for row in led.rows("SELECT menu_key FROM menus")}
    now = utcnow()
    changed = False
    for index, (key, route, label_zh, label_en) in enumerate(DEFAULT_MENUS):
        if key in existing:
            cur = led.conn.execute(
                "UPDATE menus SET sort_order=?, route=?, label_zh=?, label_en=? WHERE menu_key=? "
                "AND (sort_order != ? OR route != ? OR label_zh != ? OR label_en != ?)",
                (index + 1, route, label_zh, label_en, key, index + 1, route, label_zh, label_en),
            )
            if cur.rowcount:
                changed = True
            continue
        led.conn.execute(
            "INSERT INTO menus(menu_key, route, label_zh, label_en, sort_order, enabled, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
            (key, route, label_zh, label_en, index + 1, now, now),
        )
        changed = True
    if RETIRED_MENU_KEYS:
        placeholders = ",".join("?" * len(RETIRED_MENU_KEYS))
        cur = led.conn.execute(
            f"UPDATE menus SET enabled=0 WHERE menu_key IN ({placeholders}) AND enabled=1",
            RETIRED_MENU_KEYS,
        )
        if cur.rowcount:
            changed = True
    if changed:
        led.conn.commit()


def ensure_defaults_for_settings(ledger_path: str) -> None:
    led = Ledger(ledger_path)
    try:
        ensure_defaults(led)
    finally:
        led.close()


def authenticate(led: Ledger, username: str, password: str) -> dict[str, Any] | None:
    rows = led.rows("SELECT * FROM users WHERE username = ?", (str(username or "").strip(),))
    if not rows:
        return None
    if not verify_password(password, rows[0]["password_hash"]):
        return None
    return _user_public(rows[0])


def create_session(led: Ledger, username: str, *, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    now = time.time()
    led.conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (_iso(now),))
    token = secrets.token_urlsafe(32)
    led.conn.execute(
        "INSERT INTO sessions(token, username, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, username, _iso(now), _iso(now + ttl_seconds)),
    )
    led.conn.commit()
    return token


def get_session_user(led: Ledger, token: str) -> dict[str, Any] | None:
    if not token:
        return None
    rows = led.rows(
        "SELECT u.*, s.expires_at AS session_expires_at FROM sessions s "
        "JOIN users u ON u.username = s.username WHERE s.token = ?",
        (token,),
    )
    if not rows:
        return None
    if str(rows[0]["session_expires_at"]) <= _iso(time.time()):
        led.conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        led.conn.commit()
        return None
    return _user_public(rows[0])


def delete_session(led: Ledger, token: str) -> None:
    if token:
        led.conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        led.conn.commit()


def list_users(led: Ledger) -> list[dict[str, Any]]:
    return [_user_public(row) for row in led.rows("SELECT * FROM users ORDER BY id")]


def get_user(led: Ledger, user_id: int) -> dict[str, Any] | None:
    rows = led.rows("SELECT * FROM users WHERE id = ?", (int(user_id),))
    return _user_public(rows[0]) if rows else None


def create_user(led: Ledger, username: str, password: str, role: str = "operator", display_name: str = "") -> dict[str, Any]:
    username = str(username or "").strip()
    if not username or len(username) < 2:
        raise ValueError("username must be at least 2 characters")
    if role not in USER_ROLES:
        raise ValueError(f"role must be one of {', '.join(USER_ROLES)}")
    if len(str(password or "")) < 6:
        raise ValueError("password must be at least 6 characters")
    if led.rows("SELECT id FROM users WHERE username = ?", (username,)):
        raise ValueError("username already exists")
    now = utcnow()
    cur = led.conn.execute(
        "INSERT INTO users(username, password_hash, role, display_name, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (username, hash_password(password), role, display_name.strip() or username, now, now),
    )
    led.conn.commit()
    user = get_user(led, int(cur.lastrowid or 0))
    assert user is not None
    return user


def update_user(
    led: Ledger,
    user_id: int,
    *,
    role: str | None = None,
    display_name: str | None = None,
    password: str | None = None,
) -> dict[str, Any] | None:
    rows = led.rows("SELECT * FROM users WHERE id = ?", (int(user_id),))
    if not rows:
        return None
    row = rows[0]
    new_role = row["role"] if role is None else str(role)
    if new_role not in USER_ROLES:
        raise ValueError(f"role must be one of {', '.join(USER_ROLES)}")
    if row["role"] == "admin" and new_role != "admin":
        admins = int(led.rows("SELECT COUNT(*) AS n FROM users WHERE role = 'admin'")[0]["n"] or 0)
        if admins <= 1:
            raise ValueError("cannot demote the last admin")
    new_name = row["display_name"] if display_name is None else (display_name.strip() or row["username"])
    updates = ["role = ?", "display_name = ?", "updated_at = ?"]
    params: list[Any] = [new_role, new_name, utcnow()]
    if password is not None:
        if len(str(password)) < 6:
            raise ValueError("password must be at least 6 characters")
        updates.append("password_hash = ?")
        params.append(hash_password(str(password)))
    params.append(int(user_id))
    led.conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)
    led.conn.commit()
    return get_user(led, user_id)


def delete_user(led: Ledger, user_id: int) -> bool:
    rows = led.rows("SELECT * FROM users WHERE id = ?", (int(user_id),))
    if not rows:
        return False
    row = rows[0]
    if row["role"] == "admin":
        admins = int(led.rows("SELECT COUNT(*) AS n FROM users WHERE role = 'admin'")[0]["n"] or 0)
        if admins <= 1:
            raise ValueError("cannot delete the last admin")
    led.conn.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
    led.conn.execute("DELETE FROM sessions WHERE username = ?", (row["username"],))
    led.conn.commit()
    return True


def change_password(led: Ledger, username: str, old_password: str, new_password: str) -> bool:
    rows = led.rows("SELECT * FROM users WHERE username = ?", (username,))
    if not rows or not verify_password(old_password, rows[0]["password_hash"]):
        return False
    if len(str(new_password or "")) < 6:
        raise ValueError("password must be at least 6 characters")
    led.conn.execute(
        "UPDATE users SET password_hash = ?, updated_at = ? WHERE username = ?",
        (hash_password(new_password), utcnow(), username),
    )
    led.conn.execute("DELETE FROM sessions WHERE username = ?", (username,))
    led.conn.commit()
    return True


# --- menus -------------------------------------------------------------------


def _menu_public(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "key": str(row["menu_key"]),
        "route": str(row["route"]),
        "label_zh": str(row["label_zh"]),
        "label_en": str(row["label_en"]),
        "sort_order": int(row["sort_order"]),
        "enabled": bool(row["enabled"]),
    }


def list_menus(led: Ledger, *, enabled_only: bool = False) -> list[dict[str, Any]]:
    where = " WHERE enabled = 1" if enabled_only else ""
    return [_menu_public(row) for row in led.rows(f"SELECT * FROM menus{where} ORDER BY sort_order, id")]


def create_menu(led: Ledger, *, key: str, route: str, label_zh: str, label_en: str, sort_order: int = 0, enabled: bool = True) -> dict[str, Any]:
    key = str(key or "").strip()
    route = str(route or "").strip()
    if not key or not route:
        raise ValueError("key and route are required")
    if led.rows("SELECT id FROM menus WHERE menu_key = ?", (key,)):
        raise ValueError("menu key already exists")
    now = utcnow()
    cur = led.conn.execute(
        "INSERT INTO menus(menu_key, route, label_zh, label_en, sort_order, enabled, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (key, route, label_zh.strip() or key, label_en.strip() or key, int(sort_order), 1 if enabled else 0, now, now),
    )
    led.conn.commit()
    rows = led.rows("SELECT * FROM menus WHERE id = ?", (int(cur.lastrowid or 0),))
    return _menu_public(rows[0])


def update_menu(led: Ledger, menu_id: int, **fields: Any) -> dict[str, Any] | None:
    rows = led.rows("SELECT * FROM menus WHERE id = ?", (int(menu_id),))
    if not rows:
        return None
    allowed = {"route": "route", "label_zh": "label_zh", "label_en": "label_en", "sort_order": "sort_order", "enabled": "enabled"}
    updates: list[str] = []
    params: list[Any] = []
    for name, column in allowed.items():
        if name not in fields or fields[name] is None:
            continue
        value = fields[name]
        if name == "enabled":
            value = 1 if value else 0
        elif name == "sort_order":
            value = int(value)
        else:
            value = str(value).strip()
        updates.append(f"{column} = ?")
        params.append(value)
    if not updates:
        return _menu_public(rows[0])
    updates.append("updated_at = ?")
    params.append(utcnow())
    params.append(int(menu_id))
    led.conn.execute(f"UPDATE menus SET {', '.join(updates)} WHERE id = ?", params)
    led.conn.commit()
    rows = led.rows("SELECT * FROM menus WHERE id = ?", (int(menu_id),))
    return _menu_public(rows[0])


def delete_menu(led: Ledger, menu_id: int) -> bool:
    cur = led.conn.execute("DELETE FROM menus WHERE id = ?", (int(menu_id),))
    led.conn.commit()
    return int(cur.rowcount or 0) > 0


# --- steward chat ------------------------------------------------------------


def list_chat(led: Ledger, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = led.rows("SELECT * FROM chat_messages ORDER BY id DESC LIMIT ?", (int(limit),))
    return [
        {
            "id": int(row["id"]),
            "ts": str(row["ts"]),
            "role": str(row["role"]),
            "username": str(row["username"]),
            "content": str(row["content"]),
            "req_id": str(row["req_id"]),
        }
        for row in reversed(rows)
    ]


def add_chat(led: Ledger, role: str, content: str, *, username: str = "", req_id: str = "") -> dict[str, Any]:
    now = utcnow()
    cur = led.conn.execute(
        "INSERT INTO chat_messages(ts, role, username, content, req_id) VALUES (?, ?, ?, ?, ?)",
        (now, role, username, str(content)[:4000], req_id),
    )
    led.conn.commit()
    return {
        "id": int(cur.lastrowid or 0),
        "ts": now,
        "role": role,
        "username": username,
        "content": str(content)[:4000],
        "req_id": req_id,
    }
