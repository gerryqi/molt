"""Schema versioning: PRAGMA user_version migrations stay idempotent on new and old databases."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from molt import ledger as ledger_module
from molt.ledger import SCHEMA_VERSION, Ledger, apply_migrations

OLD_SCHEMA = """
CREATE TABLE requirements (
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
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    requirement_id INTEGER NOT NULL,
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
INSERT INTO requirements(req_id, title, created_at, updated_at)
    VALUES('REQ-OLD-1', 'legacy card', '2026-01-01', '2026-01-01');
INSERT INTO tasks(requirement_id, title, created_at, updated_at)
    VALUES(1, 'legacy task', '2026-01-01', '2026-01-01');
"""


class MigrationTest(unittest.TestCase):
    def test_fresh_database_is_at_current_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                version = led.conn.execute("PRAGMA user_version").fetchone()[0]
                self.assertEqual(version, SCHEMA_VERSION)
                self.assertEqual(led.schema_version, SCHEMA_VERSION)
                cols = {row[1] for row in led.conn.execute("PRAGMA table_info(tasks)")}
                for name in ("branch", "worktree", "artifact_path", "verdict", "failure_class"):
                    self.assertIn(name, cols)
                knowledge_cols = {row[1] for row in led.conn.execute("PRAGMA table_info(knowledge)")}
                for name in ("trust", "source", "sha256", "expires_at"):
                    self.assertIn(name, knowledge_cols)
                tables = {row[0] for row in led.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for name in ("proposals", "knowledge_conflicts", "users", "sessions", "menus", "chat_messages", "settings"):
                    self.assertIn(name, tables)
                indexes = {row[0] for row in led.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
                self.assertIn("idx_proposals_single_flight", indexes)
            finally:
                led.close()

    def test_old_database_upgrades_columns_and_keeps_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.sqlite"
            conn = sqlite3.connect(str(path))
            conn.executescript(OLD_SCHEMA)
            conn.commit()
            conn.close()

            led = Ledger(str(path))
            try:
                version = led.conn.execute("PRAGMA user_version").fetchone()[0]
                self.assertEqual(version, SCHEMA_VERSION)
                cols = {row[1] for row in led.conn.execute("PRAGMA table_info(tasks)")}
                for name in ("branch", "worktree", "artifact_path", "verdict", "failure_class"):
                    self.assertIn(name, cols)
                rows = led.rows("SELECT * FROM tasks")
                self.assertEqual(len(rows), 1)
                # old rows get defaults, never NULL
                self.assertEqual(rows[0]["failure_class"], "")
                self.assertEqual(rows[0]["branch"], "")
                self.assertEqual(led.rows("SELECT node_id FROM requirements")[0]["node_id"], "")
                led.update_task(1, failure_class="tests_failed")
                self.assertEqual(led.rows("SELECT failure_class FROM tasks")[0]["failure_class"], "tests_failed")
                tables = {row[0] for row in led.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for name in ("proposals", "knowledge_conflicts"):
                    self.assertIn(name, tables)
            finally:
                led.close()

            # reopening is a no-op and keeps the row
            again = Ledger(str(path))
            try:
                self.assertEqual(again.conn.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
                self.assertEqual(again.rows("SELECT COUNT(*) AS n FROM tasks")[0]["n"], 1)
            finally:
                again.close()

    def test_apply_migrations_respects_target_version(self):
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(ledger_module.SCHEMA)
            self.assertEqual(apply_migrations(conn, target_version=1), 1)
            cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
            self.assertNotIn("failure_class", cols)
            self.assertEqual(apply_migrations(conn), SCHEMA_VERSION)
            cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
            self.assertIn("failure_class", cols)
            # running again is idempotent
            self.assertEqual(apply_migrations(conn), SCHEMA_VERSION)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
