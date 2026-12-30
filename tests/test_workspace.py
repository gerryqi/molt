"""Nova plan P1: workspace profiles + ledger workspace_id scoping (schema 9)."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from molt import ledger as ledger_module, sandbox, workspace
from molt.ledger import Ledger, apply_migrations


class TestSelfProfile(unittest.TestCase):
    def test_constants_match_legacy_literals(self):
        # Regression guard: the self profile must reproduce the historical hard-coded values.
        self.assertEqual(sandbox.FROZEN_FILES, workspace.SELF_FROZEN)
        self.assertEqual(sandbox.EDITABLE_FILES, workspace.SELF_EDITABLE)
        self.assertEqual(
            [p.pattern for p in sandbox.NEW_FILE_PATTERNS], list(workspace.SELF_NEW_FILE_PATTERNS)
        )
        self.assertIn("只能新建 src/molt/*.py 或 tests/auto/test_*.py", sandbox.PATH_RULE_TEXT)

    def test_current_defaults_to_self(self):
        old = os.environ.pop(workspace.WORKSPACE_ENV, None)
        try:
            self.assertEqual(workspace.current().id, "self")
            self.assertEqual(workspace.current().mode, "self")
            self.assertEqual(workspace.current().deploy, "anchor")
        finally:
            if old is not None:
                os.environ[workspace.WORKSPACE_ENV] = old


class TestNovaProfile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_registry_roundtrip_and_derivation(self):
        prof = workspace.register_profile(
            self.state, "nova-demo", {"pkg": "app", "project_name": "Demo", "goal": "做一个待办应用"}
        )
        self.assertEqual(prof.mode, "nova")
        self.assertEqual(prof.deploy, "none")
        self.assertEqual(prof.src_dir, "src/app")
        self.assertEqual(prof.editable, ())
        self.assertEqual(prof.frozen, ())
        self.assertEqual(prof.auto_exception, "")
        self.assertIn("^src/app/[a-z_][a-z0-9_]*\\.py$", prof.new_file_patterns)
        self.assertIn("src/app/*.py", prof.path_rule_text())
        again = workspace.get_profile("nova-demo", self.state)
        self.assertEqual(again.pkg, "app")

    def test_unknown_workspace_raises(self):
        with self.assertRaises(ValueError):
            workspace.get_profile("nope", self.state)

    def test_nova_path_validation_allows_instance_files(self):
        prof = workspace.register_profile(self.state, "nova-x", {"pkg": "app"})
        self.assertTrue(any(p.match("src/app/core.py") for p in prof.compiled_new_file()))
        self.assertTrue(any(p.match("tests/test_core.py") for p in prof.compiled_new_file()))
        self.assertFalse(any(p.match("docs/x.py") for p in prof.compiled_new_file()))


class TestWorkspaceScopeMigration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "ledger.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def _ledger(self) -> Ledger:
        return Ledger(self.db)

    def test_new_db_has_columns_and_defaults_self(self):
        led = self._ledger()
        rid = led.add_requirement({"req_id": "REQ-W-1", "title": "t"})
        row = led.rows("SELECT workspace_id FROM requirements WHERE id = ?", (rid,))[0]
        self.assertEqual(row["workspace_id"], "self")
        for table in ("requirements", "tasks", "knowledge", "seen"):
            cols = {c[1] for c in led.conn.execute(f"PRAGMA table_info({table})").fetchall()}
            self.assertIn("workspace_id", cols, table)
        led.close()

    def test_seen_is_scoped_per_workspace(self):
        led = self._ledger()
        led.mark_seen(["ext-1"], workspace_id="nova-a")
        self.assertTrue(led.is_seen("ext-1", workspace_id="nova-a"))
        self.assertFalse(led.is_seen("ext-1"))  # self has not seen it
        led.close()

    def test_upgrade_legacy_seen_table(self):
        # Build a pre-009 database, then migrate: rows survive and PK becomes composite.
        conn = sqlite3.connect(self.db)
        conn.executescript(
            """
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE requirements(id INTEGER PRIMARY KEY, req_id TEXT UNIQUE, title TEXT,
                source TEXT DEFAULT '', source_url TEXT DEFAULT '', priority TEXT DEFAULT 'medium',
                status TEXT DEFAULT 'proposed', md_path TEXT DEFAULT '', motivation TEXT DEFAULT '',
                acceptance_json TEXT DEFAULT '[]', change_points_json TEXT DEFAULT '[]',
                node_id TEXT DEFAULT '', created_at TEXT, updated_at TEXT);
            CREATE TABLE tasks(id INTEGER PRIMARY KEY, requirement_id INTEGER, title TEXT,
                instructions TEXT DEFAULT '', status TEXT DEFAULT 'queued', result TEXT DEFAULT '',
                branch TEXT DEFAULT '', worktree TEXT DEFAULT '', artifact_path TEXT DEFAULT '',
                verdict TEXT DEFAULT '', failure_class TEXT DEFAULT '', lease_owner TEXT DEFAULT '',
                lease_expires_at TEXT DEFAULT '', attempts INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT);
            CREATE TABLE artifacts(id INTEGER PRIMARY KEY, task_id INTEGER, kind TEXT, path TEXT,
                sha256 TEXT DEFAULT '', created_at TEXT);
            CREATE TABLE knowledge(id INTEGER PRIMARY KEY, kind TEXT, content TEXT, refs TEXT,
                created_at TEXT);
            CREATE TABLE events(id INTEGER PRIMARY KEY, ts TEXT, actor TEXT, action TEXT,
                entity TEXT, detail TEXT, prev_hash TEXT, hash TEXT);
            CREATE TABLE seen(external_id TEXT PRIMARY KEY, first_seen_at TEXT NOT NULL);
            INSERT INTO seen(external_id, first_seen_at) VALUES('legacy-1', '2026-01-01T00:00:00+00:00');
            """
        )
        conn.execute("PRAGMA user_version=8")
        try:
            apply_migrations(conn, 9)
            cols = {c[1] for c in conn.execute("PRAGMA table_info(seen)").fetchall()}
            self.assertIn("workspace_id", cols)
            row = conn.execute("SELECT workspace_id FROM seen WHERE external_id='legacy-1'").fetchone()
            self.assertEqual(row[0], "self")
            # composite PK: same external_id may exist for another workspace
            conn.execute("INSERT INTO seen VALUES('legacy-1', 'nova-a', '2026-01-02T00:00:00+00:00')")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM seen").fetchone()[0], 2)
        finally:
            conn.close()

    def test_repair_v9_db_missing_llm_trace_scope(self):
        # Live drift: early 009 stamped user_version=9 before its llm_trace entry
        # existed; migration 010 must add the column without touching rows.
        conn = sqlite3.connect(self.db)
        conn.executescript(
            """
            CREATE TABLE llm_trace(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT '', task_id INTEGER, purpose TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '', tokens INTEGER NOT NULL DEFAULT 0,
                elapsed_s REAL NOT NULL DEFAULT 0, ok INTEGER NOT NULL DEFAULT 1,
                error TEXT NOT NULL DEFAULT '', in_chars INTEGER NOT NULL DEFAULT 0,
                out_chars INTEGER NOT NULL DEFAULT 0, preview_in TEXT NOT NULL DEFAULT '',
                preview_out TEXT NOT NULL DEFAULT '');
            INSERT INTO llm_trace(ts, role) VALUES('2026-12-29T00:00:00+00:00', 'scout');
            """
        )
        conn.execute("PRAGMA user_version=9")
        try:
            version = apply_migrations(conn, ledger_module.SCHEMA_VERSION)
            self.assertEqual(version, ledger_module.SCHEMA_VERSION)
            cols = {c[1] for c in conn.execute("PRAGMA table_info(llm_trace)").fetchall()}
            self.assertIn("workspace_id", cols)
            row = conn.execute("SELECT workspace_id FROM llm_trace").fetchone()
            self.assertEqual(row[0], "self")
            # idempotent second pass
            self.assertEqual(apply_migrations(conn, ledger_module.SCHEMA_VERSION), ledger_module.SCHEMA_VERSION)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
