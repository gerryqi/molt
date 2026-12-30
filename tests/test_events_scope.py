"""Events carry workspace_id (migration 011): audit writes the current workspace, list filters by it."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import api, workspace
from molt.config import Settings
from molt.ledger import SCHEMA_VERSION, Ledger, apply_migrations


def _settings(tmp: Path) -> Settings:
    state = tmp / "state"
    state.mkdir(parents=True, exist_ok=True)
    return Settings(
        repo_root=tmp,
        requirements_dir=tmp / "requirements",
        state_dir=state,
        ledger_path=str(state / "ledger.sqlite"),
    )


class EventsScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = _settings(self.tmp)

    def test_audit_stamps_workspace_and_list_filters(self):
        led = Ledger(self.settings.ledger_path)
        led.audit("scout", "cycle_done", "scout:cycle")
        with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "nova-a"}):
            led.audit("scout", "cycle_done", "scout:cycle")
        out_self = api.list_events(self.settings, workspace="self")
        out_nova = api.list_events(self.settings, workspace="nova-a")
        self.assertEqual(len(out_self["items"]), 1)
        self.assertEqual(len(out_nova["items"]), 1)
        self.assertEqual(out_self["items"][0]["entity"], "scout:cycle")
        cols = {r[1] for r in led.conn.execute("PRAGMA table_info(events)")}
        self.assertIn("workspace_id", cols)
        # chain still verifies after the new column joined the insert
        self.assertTrue(led.verify_audit())
        led.close()

    def test_legacy_v10_events_get_column_backfilled_to_self(self):
        led = Ledger(self.settings.ledger_path)
        led.audit("admin", "login", "user:admin")
        led.conn.execute("DROP INDEX IF EXISTS idx_events_workspace_id")
        led.conn.execute("ALTER TABLE events DROP COLUMN workspace_id")
        led.conn.execute("PRAGMA user_version = 10")
        led.conn.commit()
        self.assertEqual(apply_migrations(led.conn), SCHEMA_VERSION)
        rows = led.rows("SELECT workspace_id FROM events")
        self.assertEqual([r["workspace_id"] for r in rows], ["self"])
        out = api.list_events(self.settings, workspace="self")
        self.assertEqual(len(out["items"]), 1)
        led.close()
