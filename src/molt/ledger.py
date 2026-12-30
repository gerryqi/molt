"""Ledger: shared knowledge base (SQLite) for Scout, Steward, Artisan and Anchor.

Tables: meta, requirements, tasks, artifacts, knowledge, events (hash-chained), seen.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Callable

from . import workspace as _workspace

from . import secret_hygiene

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS requirements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    req_id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'proposed',
    md_path TEXT NOT NULL DEFAULT '',
    motivation TEXT NOT NULL DEFAULT '',
    acceptance_json TEXT NOT NULL DEFAULT '[]',
    change_points_json TEXT NOT NULL DEFAULT '[]',
    node_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    requirement_id INTEGER NOT NULL REFERENCES requirements(id),
    title TEXT NOT NULL,
    instructions TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    assignee TEXT NOT NULL DEFAULT '',
    lease_expires_at TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    result_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER REFERENCES tasks(id),
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL DEFAULT 'lesson',
    content TEXT NOT NULL,
    refs TEXT NOT NULL DEFAULT '',
    trust TEXT NOT NULL DEFAULT 'internal_verified',
    source TEXT NOT NULL DEFAULT 'system',
    sha256 TEXT NOT NULL DEFAULT '',
    expires_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    details_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS seen (
    external_id TEXT PRIMARY KEY,
    first_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS seeds (
    version INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL,
    path TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'self',
    workspace TEXT NOT NULL DEFAULT '.',
    content TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feature_nodes (
    node_id TEXT PRIMARY KEY,
    parent_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'seed',
    deps_json TEXT NOT NULL DEFAULT '[]',
    acceptance_json TEXT NOT NULL DEFAULT '[]',
    path TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'proposed',
    generation INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_proposals_single_flight
    ON proposals(key) WHERE status IN ('proposed', 'evaluating', 'evaluated_pass');

CREATE TABLE IF NOT EXISTS knowledge_conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    old_id INTEGER NOT NULL,
    new_id INTEGER NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    resolved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_trace (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    task_id INTEGER,
    purpose TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    tokens INTEGER NOT NULL DEFAULT 0,
    elapsed_s REAL NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 1,
    error TEXT NOT NULL DEFAULT '',
    in_chars INTEGER NOT NULL DEFAULT 0,
    out_chars INTEGER NOT NULL DEFAULT 0,
    preview_in TEXT NOT NULL DEFAULT '',
    preview_out TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_llm_trace_role ON llm_trace(role, id);
CREATE INDEX IF NOT EXISTS idx_llm_trace_task ON llm_trace(task_id, id);
"""


SCHEMA_VERSION = 13


def _ws_scope(workspace_id: str | None) -> str:
    """None => active profile; '' => all workspaces (console/ops reads)."""
    if workspace_id == "":
        return "*"
    return str(workspace_id or _workspace.current_id())

# --- knowledge trust tiers (B-03) ------------------------------------------
KNOWLEDGE_TRUST_LEVELS = (
    "operator",
    "internal_verified",
    "internal_telemetry",
    "external_untrusted",
    "quarantine",
    "legacy",
)
PROMPT_TRUST_LEVELS = ("operator", "internal_verified")
ALLOWED_KNOWLEDGE_SOURCES = (
    "operator",
    "system",
    "steward",
    "anchor",
    "artisan",
    "planner",
    "scout",
    "recovery",
)
DEFAULT_TRUST_BY_SOURCE = {"operator": "operator"}
MAX_KNOWLEDGE_CHARS = 1200
_KNOWLEDGE_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)")
_KNOWLEDGE_SECRET_RE = re.compile(
    r"(?i)(?:api[_-]?key\s*[:=]|token\s*[:=]|password\s*[:=]|secret\s*[:=]|bearer\s+\S+|sk-[a-z0-9]{8,}|MOLT_LLM_|\.env\b)"
)


def clean_knowledge_content(content: str) -> str:
    """Whitelist-and-clean gate for knowledge writes: no URLs, secrets or long raw text."""
    text = str(content or "").strip()
    if not text:
        raise ValueError("knowledge content is empty")
    if len(text) > MAX_KNOWLEDGE_CHARS:
        raise ValueError(f"knowledge content too long: {len(text)} > {MAX_KNOWLEDGE_CHARS}")
    if _KNOWLEDGE_URL_RE.search(text):
        raise ValueError("knowledge content contains a URL (rejected)")
    if _KNOWLEDGE_SECRET_RE.search(text):
        raise ValueError("knowledge content contains credential-like text (rejected)")
    return text


def knowledge_sha256(content: str) -> str:
    return hashlib.sha256(str(content or "").encode("utf-8")).hexdigest()


def normalize_expires_at(value: str) -> str:
    """Validate/normalize an optional ISO-8601 expiry timestamp ('' means no expiry)."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid knowledge expires_at: {raw!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def is_knowledge_expired(expires_at: str, now: datetime | None = None) -> bool:
    raw = str(expires_at or "").strip()
    if not raw:
        return False
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return True
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return parsed <= current


PROMPT_EXCLUDED_KINDS = ("episode",)
KNOWLEDGE_DECAY_DAYS = {"lesson": 30, "workflow": 90}


def _parse_iso(raw: str) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def knowledge_prompt_safe(row: dict[str, Any], now: datetime | None = None) -> bool:
    """Only operator / internal_verified, non-episode, unexpired and undecayed entries may enter prompts."""
    trust = str(row.get("trust", "") or "")
    if trust not in PROMPT_TRUST_LEVELS:
        return False
    kind = str(row.get("kind", "") or "")
    if kind in PROMPT_EXCLUDED_KINDS:
        return False
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    if is_knowledge_expired(str(row.get("expires_at", "") or ""), current):
        return False
    decay_days = KNOWLEDGE_DECAY_DAYS.get(kind)
    if decay_days:
        created = _parse_iso(str(row.get("created_at", "") or ""))
        if created is not None and (current - created).total_seconds() > decay_days * 86400:
            return False
    return True


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> bool:
    """Add a column when missing. Idempotent: safe to run on every startup."""
    if column in _table_columns(conn, table):
        return False
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    return True


def _migration_001_task_columns(conn: sqlite3.Connection) -> None:
    """Columns that predate schema versioning (idempotent for old databases)."""
    for column, decl in (
        ("branch", "TEXT NOT NULL DEFAULT ''"),
        ("worktree", "TEXT NOT NULL DEFAULT ''"),
        ("artifact_path", "TEXT NOT NULL DEFAULT ''"),
        ("verdict", "TEXT NOT NULL DEFAULT ''"),
    ):
        _ensure_column(conn, "tasks", column, decl)
    _ensure_column(conn, "requirements", "node_id", "TEXT NOT NULL DEFAULT ''")


def _migration_002_task_failure_class(conn: sqlite3.Connection) -> None:
    """Deterministic failure class for task diagnostics (tests_failed / model_truncated / ...)."""
    _ensure_column(conn, "tasks", "failure_class", "TEXT NOT NULL DEFAULT ''")


def _migration_003_knowledge_trust(conn: sqlite3.Connection) -> None:
    """Knowledge trust tiers (B-03): add columns, mark existing rows legacy and hash them."""
    for column, decl in (
        ("trust", "TEXT NOT NULL DEFAULT 'legacy'"),
        ("source", "TEXT NOT NULL DEFAULT 'legacy_migration'"),
        ("sha256", "TEXT NOT NULL DEFAULT ''"),
        ("expires_at", "TEXT NOT NULL DEFAULT ''"),
    ):
        _ensure_column(conn, "knowledge", column, decl)
    rows = conn.execute("SELECT id, content FROM knowledge WHERE trust = 'legacy'").fetchall()
    for row in rows:
        digest = hashlib.sha256(str(row[1] or "").encode("utf-8")).hexdigest()
        conn.execute(
            "UPDATE knowledge SET trust = 'legacy', source = 'legacy_migration', sha256 = ? WHERE id = ?",
            (digest, row[0]),
        )


def _migration_004_proposals_and_conflicts(conn: sqlite3.Connection) -> None:
    """Proposal state machine (B-05) and knowledge conflict queue (B-06) tables."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS proposals ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'proposed', "
        "generation INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 0, "
        "payload_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_proposals_single_flight "
        "ON proposals(key) WHERE status IN ('proposed', 'evaluating', 'evaluated_pass')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS knowledge_conflicts ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL, old_id INTEGER NOT NULL, "
        "new_id INTEGER NOT NULL, reason TEXT NOT NULL DEFAULT '', resolved INTEGER NOT NULL DEFAULT 0, "
        "created_at TEXT NOT NULL)"
    )


def _migration_005_proposal_active_index(conn: sqlite3.Connection) -> None:
    """Single-flight index also covers evaluated_pass (awaiting deploy)."""
    conn.execute("DROP INDEX IF EXISTS idx_proposals_single_flight")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_proposals_single_flight "
        "ON proposals(key) WHERE status IN ('proposed', 'evaluating', 'evaluated_pass')"
    )


def _migration_006_console_auth(conn: sqlite3.Connection) -> None:
    """Console auth, user/menu management and steward chat tables (1.1.0)."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS users ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, "
        "password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'operator', "
        "display_name TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sessions ("
        "token TEXT PRIMARY KEY, username TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS menus ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, menu_key TEXT NOT NULL UNIQUE, route TEXT NOT NULL, "
        "label_zh TEXT NOT NULL DEFAULT '', label_en TEXT NOT NULL DEFAULT '', "
        "sort_order INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1, "
        "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS chat_messages ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, role TEXT NOT NULL, "
        "username TEXT NOT NULL DEFAULT '', content TEXT NOT NULL, req_id TEXT NOT NULL DEFAULT '')"
    )


def _migration_007_settings(conn: sqlite3.Connection) -> None:
    """Runtime system settings table (1.2.0) and System Settings menu entry before Ops."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS settings ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL)"
    )
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    existing = {row[0] for row in conn.execute("SELECT menu_key FROM menus").fetchall()}
    if "settings" not in existing:
        if "ops" in existing:
            conn.execute("UPDATE menus SET sort_order = 12 WHERE menu_key = 'ops'")
        conn.execute(
            "INSERT INTO menus(menu_key, route, label_zh, label_en, sort_order, enabled, created_at, updated_at) "
            "VALUES ('settings', '/settings', '系统设置', 'System Settings', 11, 1, ?, ?)",
            (now, now),
        )


def _migration_008_llm_trace(conn: sqlite3.Connection) -> None:
    """Per-role LLM call tracing (round trace view for the console roles/task pages)."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS llm_trace ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', "
        "task_id INTEGER, purpose TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', "
        "tokens INTEGER NOT NULL DEFAULT 0, elapsed_s REAL NOT NULL DEFAULT 0, "
        "ok INTEGER NOT NULL DEFAULT 1, error TEXT NOT NULL DEFAULT '', "
        "in_chars INTEGER NOT NULL DEFAULT 0, out_chars INTEGER NOT NULL DEFAULT 0, "
        "preview_in TEXT NOT NULL DEFAULT '', preview_out TEXT NOT NULL DEFAULT '')"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_trace_role ON llm_trace(role, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_trace_task ON llm_trace(task_id, id)")


def _migration_009_workspace_scope(conn: sqlite3.Connection) -> None:
    """Scope rows by workspace (nova plan P1): instance-data tables gain workspace_id.

    Existing rows belong to the Molt self instance ('self'). `seen` is rebuilt with
    PK (external_id, workspace_id) so parallel instances can track the same external
    item without suppressing each other's dedupe.
    """
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    for table in ("requirements", "tasks", "knowledge", "seen", "llm_trace"):
        if table in existing:
            _ensure_column(conn, table, "workspace_id", "TEXT NOT NULL DEFAULT 'self'")
    pk_cols = [c[1] for c in conn.execute("PRAGMA table_info(seen)").fetchall() if c[5] > 0]
    if pk_cols and pk_cols != ["external_id", "workspace_id"]:
        conn.executescript(
            """
            CREATE TABLE seen__009 (
                external_id   TEXT NOT NULL,
                workspace_id  TEXT NOT NULL DEFAULT 'self',
                first_seen_at TEXT NOT NULL,
                PRIMARY KEY (external_id, workspace_id)
            );
            INSERT INTO seen__009(external_id, workspace_id, first_seen_at)
                SELECT external_id, 'self', first_seen_at FROM seen;
            DROP TABLE seen;
            ALTER TABLE seen__009 RENAME TO seen;
            """
        )


def _migration_010_llm_trace_scope(conn: sqlite3.Connection) -> None:
    """Repair databases stamped v9 by the early 009 that missed `llm_trace` (nova P2 drift).

    `_today_llm_calls`/trace inserts need `workspace_id` on `llm_trace`; a DB whose
    user_version was already 9 when 009 gained the llm_trace entry never got the ALTER.
    """
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "llm_trace" in existing:
        _ensure_column(conn, "llm_trace", "workspace_id", "TEXT NOT NULL DEFAULT 'self'")


def _migration_011_event_scope(conn: sqlite3.Connection) -> None:
    """Give audit events a workspace_id (workshop P1): legacy rows belong to 'self'."""
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "events" in existing:
        _ensure_column(conn, "events", "workspace_id", "TEXT NOT NULL DEFAULT 'self'")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_workspace_id ON events(workspace_id, id)")


def _migration_012_seed_feature_scope(conn: sqlite3.Connection) -> None:
    """Scope the seed version log and the feature-tree cache by workspace (incubation P2)."""
    seeds_cols = _table_columns(conn, "seeds")
    if seeds_cols and "workspace_id" not in seeds_cols:
        conn.execute("ALTER TABLE seeds ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'self'")
    if seeds_cols:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_seeds_workspace ON seeds(workspace_id, version)")
    fn_cols = _table_columns(conn, "feature_nodes")
    if fn_cols and "workspace_id" not in fn_cols:
        conn.executescript(
            """
            CREATE TABLE feature_nodes__012 (
                workspace_id    TEXT NOT NULL DEFAULT 'self',
                node_id         TEXT NOT NULL,
                parent_id       TEXT NOT NULL DEFAULT '',
                title           TEXT NOT NULL DEFAULT '',
                status          TEXT NOT NULL DEFAULT 'seed',
                deps_json       TEXT NOT NULL DEFAULT '[]',
                acceptance_json TEXT NOT NULL DEFAULT '[]',
                path            TEXT NOT NULL DEFAULT '',
                updated_at      TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (workspace_id, node_id)
            );
            INSERT INTO feature_nodes__012(
                workspace_id, node_id, parent_id, title, status, deps_json, acceptance_json, path, updated_at
            )
                SELECT 'self', node_id, parent_id, title, status, deps_json, acceptance_json, path, updated_at
                FROM feature_nodes;
            DROP TABLE feature_nodes;
            ALTER TABLE feature_nodes__012 RENAME TO feature_nodes;
            """
        )


def _migration_013_seed_version_composite(conn: sqlite3.Connection) -> None:
    """Seed versions are numbered per workspace: PK becomes (workspace_id, version)."""
    cols = conn.execute("PRAGMA table_info(seeds)").fetchall()
    if not cols:
        return
    pk_cols = [c[1] for c in cols if c[5] > 0]
    if pk_cols == ["workspace_id", "version"]:
        return
    conn.executescript(
        """
        CREATE TABLE seeds__013 (
            workspace_id TEXT NOT NULL DEFAULT 'self',
            version      INTEGER NOT NULL,
            sha256       TEXT NOT NULL,
            path         TEXT NOT NULL DEFAULT '',
            mode         TEXT NOT NULL DEFAULT 'self',
            workspace    TEXT NOT NULL DEFAULT '.',
            content      TEXT NOT NULL DEFAULT '',
            created_at   TEXT NOT NULL,
            PRIMARY KEY (workspace_id, version)
        );
        INSERT INTO seeds__013(workspace_id, version, sha256, path, mode, workspace, content, created_at)
            SELECT workspace_id, version, sha256, path, mode, workspace, content, created_at FROM seeds;
        DROP TABLE seeds;
        ALTER TABLE seeds__013 RENAME TO seeds;
        """
    )


MIGRATIONS: tuple[tuple[int, Callable[[sqlite3.Connection], None]], ...] = (
    (1, _migration_001_task_columns),
    (2, _migration_002_task_failure_class),
    (3, _migration_003_knowledge_trust),
    (4, _migration_004_proposals_and_conflicts),
    (5, _migration_005_proposal_active_index),
    (6, _migration_006_console_auth),
    (7, _migration_007_settings),
    (8, _migration_008_llm_trace),
    (9, _migration_009_workspace_scope),
    (10, _migration_010_llm_trace_scope),
    (11, _migration_011_event_scope),
    (12, _migration_012_seed_feature_scope),
    (13, _migration_013_seed_version_composite),
)


def apply_migrations(conn: sqlite3.Connection, target_version: int = SCHEMA_VERSION) -> int:
    """Apply numbered migrations up to ``target_version``; returns the resulting user_version."""
    current = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
    for version, step in MIGRATIONS:
        if version <= current or version > target_version:
            continue
        step(conn)
        conn.execute(f"PRAGMA user_version = {int(version)}")
        conn.commit()
        current = version
    return current


class Ledger:
    """One SQLite connection per instance; WAL mode for multi-process access."""

    def __init__(self, path: str):
        self.path = os.fspath(path)
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self.schema_version = apply_migrations(self.conn)

    def close(self) -> None:
        self.conn.close()

    def rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(row) for row in self.conn.execute(sql, params).fetchall()]

    # --- meta -----------------------------------------------------------

    def get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    # --- llm trace -------------------------------------------------------

    LLM_TRACE_RETENTION = 5000

    def add_llm_trace(self, rec: dict[str, Any]) -> None:
        """Record one LLM call (role trace tab). Previews are redacted and capped."""
        self.conn.execute(
            "INSERT INTO llm_trace(ts, role, task_id, purpose, model, tokens, elapsed_s, ok, error, workspace_id,"
            " in_chars, out_chars, preview_in, preview_out)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(rec.get("ts") or utcnow()),
                str(rec.get("role", ""))[:32],
                rec.get("task_id"),
                str(rec.get("purpose", ""))[:48],
                str(rec.get("model", ""))[:64],
                int(rec.get("tokens") or 0),
                round(float(rec.get("elapsed_s") or 0.0), 2),
                1 if rec.get("ok", True) else 0,
                secret_hygiene.redact_text(str(rec.get("error", ""))[:400]),
                _ws_scope(rec.get("workspace_id")),
                int(rec.get("in_chars") or 0),
                int(rec.get("out_chars") or 0),
                secret_hygiene.redact_text(str(rec.get("preview_in", ""))[:400]),
                secret_hygiene.redact_text(str(rec.get("preview_out", ""))[:400]),
            ),
        )
        self.conn.commit()
        count = int(self.conn.execute("SELECT COUNT(*) FROM llm_trace").fetchone()[0] or 0)
        if count > self.LLM_TRACE_RETENTION:
            self.conn.execute(
                "DELETE FROM llm_trace WHERE id <= (SELECT COALESCE(MAX(id), 0) - ? FROM llm_trace)",
                (self.LLM_TRACE_RETENTION,),
            )
            self.conn.commit()

    def recent_llm_traces(
        self,
        *,
        role: str | None = None,
        task_id: int | None = None,
        limit: int = 60,
        workspace_id: str | None = None,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if workspace_id:
            where.append("workspace_id = ?")
            params.append(workspace_id)
        if role:
            where.append("role = ?")
            params.append(role)
        if task_id is not None:
            where.append("task_id = ?")
            params.append(int(task_id))
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        return self.rows(
            f"SELECT * FROM llm_trace {clause} ORDER BY id DESC LIMIT ?",
            (*params, max(1, min(int(limit), 200))),
        )

    # --- events (hash chain) --------------------------------------------

    def audit(
        self,
        actor: str,
        action: str,
        entity: str,
        details: dict[str, Any] | None = None,
        *,
        workspace_id: str | None = None,
    ) -> None:
        prev = self.conn.execute("SELECT event_hash FROM events ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = prev["event_hash"] if prev else "GENESIS"
        ts = utcnow()
        payload = secret_hygiene.redact_text(json.dumps(details or {}, sort_keys=True, ensure_ascii=False))
        raw = f"{prev_hash}|{ts}|{actor}|{action}|{entity}|{payload}"
        event_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        ws = str(workspace_id or _workspace.current_id())
        self.conn.execute(
            "INSERT INTO events(ts, actor, action, entity, details_json, prev_hash, event_hash, workspace_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, actor, action, entity, payload, prev_hash, event_hash, ws),
        )
        self.conn.commit()

    def verify_audit(self) -> bool:
        prev_hash = "GENESIS"
        for row in self.conn.execute("SELECT * FROM events ORDER BY id ASC").fetchall():
            if row["prev_hash"] != prev_hash:
                return False
            raw = f"{row['prev_hash']}|{row['ts']}|{row['actor']}|{row['action']}|{row['entity']}|{row['details_json']}"
            if hashlib.sha256(raw.encode("utf-8")).hexdigest() != row["event_hash"]:
                return False
            prev_hash = row["event_hash"]
        return True

    # --- seen/dedupe ----------------------------------------------------

    def is_seen(self, external_id: str, workspace_id: str | None = None) -> bool:
        ws = str(workspace_id or _workspace.current_id())
        return self.conn.execute(
            "SELECT 1 FROM seen WHERE external_id = ? AND workspace_id = ?", (external_id, ws)
        ).fetchone() is not None

    def mark_seen(self, external_ids: list[str], workspace_id: str | None = None) -> None:
        now = utcnow()
        ws = str(workspace_id or _workspace.current_id())
        self.conn.executemany(
            "INSERT OR IGNORE INTO seen(external_id, workspace_id, first_seen_at) VALUES (?, ?, ?)",
            [(str(ext_id), ws, now) for ext_id in external_ids],
        )
        self.conn.commit()

    # --- requirements ---------------------------------------------------

    def add_requirement(self, requirement: dict[str, Any]) -> int:
        now = utcnow()
        cur = self.conn.execute(
            "INSERT INTO requirements(req_id, title, source, source_url, priority, status, md_path, motivation, "
            "acceptance_json, change_points_json, node_id, created_at, updated_at, workspace_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                requirement["req_id"],
                requirement["title"],
                requirement.get("source", ""),
                requirement.get("source_url", ""),
                requirement.get("priority", "medium"),
                requirement.get("status", "proposed"),
                requirement.get("md_path", ""),
                requirement.get("motivation", ""),
                json.dumps(requirement.get("acceptance", []), ensure_ascii=False),
                json.dumps(requirement.get("change_points", []), ensure_ascii=False),
                requirement.get("node_id", ""),
                now,
                now,
                str(requirement.get("workspace_id") or _workspace.current_id()),
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid or 0)

    def list_requirements(
        self, status: str | None = None, limit: int = 50, workspace_id: str | None = None
    ) -> list[dict[str, Any]]:
        ws = _ws_scope(workspace_id)
        cond, params = [], []
        if status:
            cond.append("status = ?")
            params.append(status)
        if ws != "*":
            cond.append("workspace_id = ?")
            params.append(ws)
        where = f" WHERE {' AND '.join(cond)}" if cond else ""
        rows = self.rows(f"SELECT * FROM requirements{where} ORDER BY id DESC LIMIT ?", (*params, limit))
        for row in rows:
            row["acceptance"] = json.loads(row.get("acceptance_json") or "[]")
            row["change_points"] = json.loads(row.get("change_points_json") or "[]")
        return rows

    def set_requirement_status(self, req_id: str, status: str) -> None:
        self.conn.execute("UPDATE requirements SET status = ?, updated_at = ? WHERE req_id = ?", (status, utcnow(), req_id))
        self.conn.commit()

    def set_requirement_node(self, req_id: str, node_id: str) -> None:
        self.conn.execute("UPDATE requirements SET node_id = ?, updated_at = ? WHERE req_id = ?", (node_id, utcnow(), req_id))
        self.conn.commit()

    # --- seed / feature tree --------------------------------------------

    def record_seed(
        self,
        version: int,
        sha256: str,
        path: str,
        mode: str,
        workspace: str,
        content: str = "",
        *,
        workspace_id: str | None = None,
    ) -> None:
        ws = _ws_scope(workspace_id)
        if ws == "*":
            ws = _workspace.current_id()
        self.conn.execute(
            "INSERT INTO seeds(version, sha256, path, mode, workspace, content, created_at, workspace_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (version, sha256, path, mode, workspace, content, utcnow(), ws),
        )
        self.conn.commit()

    def get_seed_current(self, workspace_id: str | None = None) -> dict[str, Any] | None:
        ws = _ws_scope(workspace_id)
        if ws == "*":
            row = self.conn.execute("SELECT * FROM seeds ORDER BY version DESC LIMIT 1").fetchone()
        else:
            row = self.conn.execute(
                "SELECT * FROM seeds WHERE workspace_id = ? ORDER BY version DESC LIMIT 1", (ws,)
            ).fetchone()
        return dict(row) if row else None

    def list_seed_versions(self, limit: int = 20, workspace_id: str | None = None) -> list[dict[str, Any]]:
        ws = _ws_scope(workspace_id)
        if ws == "*":
            return self.rows(
                "SELECT version, sha256, path, mode, workspace, created_at, workspace_id FROM seeds"
                " ORDER BY version DESC LIMIT ?",
                (limit,),
            )
        return self.rows(
            "SELECT version, sha256, path, mode, workspace, created_at, workspace_id FROM seeds"
            " WHERE workspace_id = ? ORDER BY version DESC LIMIT ?",
            (ws, limit),
        )

    def sync_feature_nodes(self, nodes: list[dict[str, Any]], workspace_id: str | None = None) -> None:
        ws = _ws_scope(workspace_id)
        if ws == "*":
            ws = _workspace.current_id()
        now = utcnow()
        for node in nodes:
            self.conn.execute(
                "INSERT INTO feature_nodes(workspace_id, node_id, parent_id, title, status, deps_json,"
                " acceptance_json, path, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(workspace_id, node_id) DO UPDATE SET parent_id = excluded.parent_id,"
                " title = excluded.title, status = excluded.status, deps_json = excluded.deps_json,"
                " acceptance_json = excluded.acceptance_json, path = excluded.path,"
                " updated_at = excluded.updated_at",
                (
                    ws,
                    node["id"],
                    node.get("parent", ""),
                    node.get("title", ""),
                    node.get("status", "seed"),
                    json.dumps(node.get("deps", []), ensure_ascii=False),
                    json.dumps(node.get("acceptance", []), ensure_ascii=False),
                    node.get("path", ""),
                    now,
                ),
            )
        ids = [node["id"] for node in nodes]
        if ids:
            placeholders = ", ".join("?" for _ in ids)
            self.conn.execute(
                f"DELETE FROM feature_nodes WHERE workspace_id = ? AND node_id NOT IN ({placeholders})",
                (ws, *ids),
            )
        else:
            self.conn.execute("DELETE FROM feature_nodes WHERE workspace_id = ?", (ws,))
        self.conn.commit()

    def list_feature_nodes(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        ws = _ws_scope(workspace_id)
        if ws == "*":
            rows = self.rows("SELECT * FROM feature_nodes ORDER BY node_id")
        else:
            rows = self.rows("SELECT * FROM feature_nodes WHERE workspace_id = ? ORDER BY node_id", (ws,))
        for row in rows:
            row["deps"] = json.loads(row.get("deps_json") or "[]")
            row["acceptance"] = json.loads(row.get("acceptance_json") or "[]")
        return rows

    # --- tasks / artifacts ----------------------------------------------

    def add_task(
        self,
        requirement_id: int,
        title: str,
        instructions: str,
        status: str = "queued",
        *,
        workspace_id: str | None = None,
    ) -> int:
        now = utcnow()
        ws = _ws_scope(workspace_id)
        if ws == "*":
            ws = _workspace.current_id()
        cur = self.conn.execute(
            "INSERT INTO tasks(requirement_id, title, instructions, status, created_at, updated_at, workspace_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (requirement_id, title, instructions, status, now, now, ws),
        )
        self.conn.commit()
        return int(cur.lastrowid or 0)

    def list_tasks(
        self, status: str | tuple[str, ...] | None = None, limit: int = 50, workspace_id: str | None = None
    ) -> list[dict[str, Any]]:
        ws = _ws_scope(workspace_id)
        scope_sql = "" if ws == "*" else " AND workspace_id = ?"
        scope_params: tuple[Any, ...] = () if ws == "*" else (ws,)
        if status is None:
            where = "WHERE workspace_id = ?" if ws != "*" else ""
            return self.rows(f"SELECT * FROM tasks {where} ORDER BY id DESC LIMIT ?", (*scope_params, limit))
        if isinstance(status, str):
            return self.rows(
                f"SELECT * FROM tasks WHERE status = ?{scope_sql} ORDER BY id ASC LIMIT ?",
                (status, *scope_params, limit),
            )
        placeholders = ",".join("?" for _ in status)
        return self.rows(
            f"SELECT * FROM tasks WHERE status IN ({placeholders}){scope_sql} ORDER BY id ASC LIMIT ?",
            (*status, *scope_params, limit),
        )

    def open_task_for_requirement(self, requirement_id: int) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM tasks WHERE requirement_id = ? AND status IN ('queued','leased','done') ORDER BY id DESC LIMIT 1",
            (requirement_id,),
        ).fetchone()
        return dict(row) if row else None

    def claim_next_queued_task(
        self, assignee: str, lease_seconds: int = 900, workspace_id: str | None = None
    ) -> dict[str, Any] | None:
        ws = _ws_scope(workspace_id)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            scope = "" if ws == "*" else " AND workspace_id = ?"
            params: tuple[Any, ...] = () if ws == "*" else (ws,)
            row = self.conn.execute(
                f"SELECT * FROM tasks WHERE status = 'queued'{scope} ORDER BY id ASC LIMIT 1", params
            ).fetchone()
            if row is None:
                self.conn.commit()
                return None
            from datetime import datetime, timedelta, timezone

            expires = (datetime.now(timezone.utc) + timedelta(seconds=lease_seconds)).isoformat(timespec="seconds")
            cur = self.conn.execute(
                "UPDATE tasks SET status = 'leased', assignee = ?, lease_expires_at = ?, attempts = attempts + 1, updated_at = ? "
                "WHERE id = ? AND status = 'queued'",
                (assignee, expires, utcnow(), row["id"]),
            )
            self.conn.commit()
            if cur.rowcount != 1:
                return None
            task = dict(self.conn.execute("SELECT * FROM tasks WHERE id = ?", (row["id"],)).fetchone())
            return task
        except Exception:
            self.conn.rollback()
            raise

    def update_task(self, task_id: int, **fields: Any) -> None:
        allowed = {"status", "assignee", "lease_expires_at", "attempts", "result_summary", "branch", "worktree", "artifact_path", "verdict", "failure_class", "instructions", "title"}
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return
        updates["updated_at"] = utcnow()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        self.conn.execute(f"UPDATE tasks SET {assignments} WHERE id = ?", (*updates.values(), task_id))
        self.conn.commit()

    def release_unattempted_lease(self, task_id: int) -> None:
        """Return a leased task to the queue without counting an attempt (e.g. LLM budget exhausted)."""
        self.conn.execute(
            "UPDATE tasks SET status = 'queued', assignee = '', lease_expires_at = '', worktree = '', branch = '', "
            "attempts = MAX(attempts - 1, 0), updated_at = ? WHERE id = ? AND status = 'leased'",
            (utcnow(), task_id),
        )
        self.conn.commit()

    def release_expired_leases(self) -> list[int]:
        now = utcnow()
        rows = self.rows(
            "SELECT id FROM tasks WHERE status = 'leased' AND lease_expires_at != '' AND lease_expires_at < ?",
            (now,),
        )
        ids = [row["id"] for row in rows]
        for task_id in ids:
            self.conn.execute(
                "UPDATE tasks SET status = 'queued', assignee = '', lease_expires_at = '', updated_at = ? WHERE id = ?",
                (now, task_id),
            )
        if ids:
            self.conn.commit()
        return ids

    def add_artifact(self, task_id: int | None, kind: str, path: str, sha256: str = "", summary: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO artifacts(task_id, kind, path, sha256, summary, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (task_id, kind, path, sha256, summary, utcnow()),
        )
        self.conn.commit()
        return int(cur.lastrowid or 0)

    def artifacts_for_task(self, task_id: int) -> list[dict[str, Any]]:
        return self.rows("SELECT * FROM artifacts WHERE task_id = ? ORDER BY id ASC", (task_id,))

    # --- knowledge ------------------------------------------------------

    def add_knowledge(
        self,
        content: str,
        kind: str = "lesson",
        refs: str = "",
        *,
        trust: str | None = None,
        source: str = "system",
        expires_at: str = "",
    ) -> int:
        """Unified knowledge write gate (B-03): whitelist source, classify trust, clean content, hash."""
        source_name = str(source or "system").strip().lower()
        if source_name not in ALLOWED_KNOWLEDGE_SOURCES:
            raise ValueError(f"knowledge source not in whitelist: {source_name}")
        resolved_trust = str(trust or DEFAULT_TRUST_BY_SOURCE.get(source_name, "internal_verified")).strip().lower()
        if resolved_trust not in KNOWLEDGE_TRUST_LEVELS or resolved_trust == "legacy":
            raise ValueError(f"invalid knowledge trust level: {resolved_trust}")
        cleaned = clean_knowledge_content(content)
        normal_expires = normalize_expires_at(expires_at)
        digest = knowledge_sha256(cleaned)
        cur = self.conn.execute(
            "INSERT INTO knowledge(kind, content, refs, trust, source, sha256, expires_at, created_at, workspace_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, cleaned, refs, resolved_trust, source_name, digest, normal_expires, utcnow(),
             _workspace.current_id()),
        )
        self.conn.commit()
        knowledge_id = int(cur.lastrowid or 0)
        from .memory_links import record_link

        for ref in [token.strip() for token in str(refs or "").split(",") if token.strip()]:
            try:
                record_link(self.conn, f"knowledge:{knowledge_id}", ref, "derived_from")
            except Exception:
                continue
        return knowledge_id

    def recent_knowledge(self, limit: int = 8, workspace_id: str | None = None) -> list[dict[str, Any]]:
        ws = _ws_scope(workspace_id)
        if ws == "*":
            return self.rows("SELECT * FROM knowledge ORDER BY id DESC LIMIT ?", (limit,))
        return self.rows("SELECT * FROM knowledge WHERE workspace_id = ? ORDER BY id DESC LIMIT ?", (ws, limit))

    def recent_prompt_knowledge(self, limit: int = 8, now: datetime | None = None) -> list[dict[str, Any]]:
        """Prompt-safe knowledge: operator/internal_verified only and not expired (B-03)."""
        rows = self.recent_knowledge(limit=10000)
        selected = [row for row in rows if knowledge_prompt_safe(row, now)]
        return selected[: max(0, int(limit))]

    # --- self snapshot (used by Scout before discovering) ---------------

    def self_snapshot(self) -> dict[str, Any]:
        ws = _ws_scope(None)
        scope = "" if ws == "*" else " WHERE workspace_id = ?"
        sp: tuple[Any, ...] = () if ws == "*" else (ws,)
        status_rows = self.rows(f"SELECT status, COUNT(*) AS n FROM requirements{scope} GROUP BY status", sp)
        counts = {row["status"]: row["n"] for row in status_rows}
        recent = self.list_requirements(limit=8)
        rejected = self.rows(
            f"SELECT req_id, title, status FROM requirements WHERE status = 'blocked'{'' if ws == '*' else ' AND workspace_id = ?'} ORDER BY id DESC LIMIT 5",
            sp,
        )
        open_tasks = self.rows(
            f"SELECT id, title, status, assignee, attempts FROM tasks WHERE status NOT IN ('done', 'failed', 'cancelled'){'' if ws == '*' else ' AND workspace_id = ?'} ORDER BY id DESC LIMIT 8",
            sp,
        )
        return {
            "active_version": self.get_meta("active_version", ""),
            "previous_version": self.get_meta("previous_version", ""),
            "requirement_counts": counts,
            "recent_requirements": [
                {
                    "req_id": row["req_id"],
                    "title": row["title"],
                    "status": row["status"],
                    "priority": row["priority"],
                    "source": row["source"],
                }
                for row in recent
            ],
            "rejected_requirements": rejected,
            "open_tasks": open_tasks,
            "recent_knowledge": [row["content"] for row in self.recent_prompt_knowledge(8)],
        }


def format_snapshot(snapshot: dict[str, Any]) -> str:
    """Render the self snapshot as compact text for the Scout LLM prompt."""
    counts = snapshot.get("requirement_counts") or {}
    lines = [
        f"active_version: {snapshot.get('active_version') or '(none)'}  previous_version: {snapshot.get('previous_version') or '(none)'}",
        "requirement_counts: " + (", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "(none)"),
    ]
    if snapshot.get("recent_requirements"):
        lines.append("recent_requirements:")
        for row in snapshot["recent_requirements"]:
            lines.append(f"  - {row['req_id']} [{row['status']}/{row['priority']}] {row['title']}")
    if snapshot.get("rejected_requirements"):
        lines.append("recent_rejections:")
        for row in snapshot["rejected_requirements"]:
            lines.append(f"  - {row['req_id']} [{row['status']}] {row['title']}")
    if snapshot.get("open_tasks"):
        lines.append("open_tasks:")
        for row in snapshot["open_tasks"]:
            lines.append(f"  - #{row['id']} [{row['status']}] {row['title']}")
    if snapshot.get("recent_knowledge"):
        lines.append("recent_knowledge:")
        for item in snapshot["recent_knowledge"]:
            lines.append(f"  - {str(item)[:200]}")
    return "\n".join(lines)
