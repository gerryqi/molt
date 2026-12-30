"""Workspace-scoped role detail, activity and summary (workshop P2)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from molt import api, sandbox, summary, workspace
from molt.config import Settings
from molt.ledger import Ledger, utcnow


class RoleScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        state = self.tmp / "state"
        state.mkdir(parents=True, exist_ok=True)
        self.settings = Settings(
            repo_root=self.tmp,
            requirements_dir=self.tmp / "requirements",
            state_dir=state,
            ledger_path=str(state / "ledger.sqlite"),
        )
        self.led = Ledger(self.settings.ledger_path)
        rid = self.led.add_requirement({"req_id": "REQN-1", "title": "novel card", "workspace_id": "nova-x"})
        with mock.patch.dict(os.environ, {workspace.WORKSPACE_ENV: "nova-x"}):
            tid = self.led.add_task(rid, "do it", "x")
        self.led.conn.execute("UPDATE tasks SET assignee = 'scout-a' WHERE id = ?", (tid,))
        self.led.conn.commit()
        self.led.set_meta(sandbox.heartbeat_key("scout", "nova-x"), f"7|{utcnow()}")
        payload = {"doing": "写入需求", "detail": "x", "phase": "llm", "task_id": None, "req_id": "", "since": utcnow(), "ts": __import__('time').time()}
        self.led.set_meta(sandbox.activity_key("scout", "nova-x"), json.dumps(payload, ensure_ascii=False))
        self.led.set_meta("scout_activity", json.dumps({**payload, "doing": "self doing"}, ensure_ascii=False))
        self.led.audit("scout", "cycle_done", "scout:cycle", workspace_id="nova-x")
        self.led.audit("scout", "cycle_done", "scout:cycle")
        self.led.close()

    def test_role_detail_scopes_heartbeat_activity_tasks_events(self):
        d = api.get_role_detail(self.settings, "scout", "nova-x")
        self.assertTrue(d["online"])
        self.assertEqual(d["activity"]["doing"], "写入需求")
        self.assertEqual(len(d["active_tasks"]), 1)
        self.assertEqual(d["last_event"]["entity"], "scout:cycle")
        own = api.get_role_detail(self.settings, "scout")
        self.assertFalse(own["online"])
        self.assertEqual(own["activity"]["doing"], "self doing")
        self.assertEqual(own["active_tasks"], [])

    def test_summary_scopes_counts_and_events(self):
        nova = summary.collect_summary(self.settings, workspace="nova-x")
        self.assertEqual(nova["counts"]["requirements"], {"proposed": 1})
        self.assertEqual(len(nova["recent_events"]), 1)
        self.assertEqual(nova["meta"]["active_version"], "")
        own = summary.collect_summary(self.settings)
        self.assertEqual(own["counts"]["requirements"], {})
        self.assertEqual(len(own["recent_events"]), 1)


if __name__ == "__main__":
    unittest.main()
