"""Contract tests for scout.requeue_stale_blocked (option B: blocked -> proposed with cap)."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from molt import scout
from molt.ledger import Ledger


def _make_ledger(tmp):
    led = Ledger(str(Path(tmp) / "ledger.db"))
    return led


def _iso(hours_ago: float) -> str:
    ts = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    return ts.replace(tzinfo=None).isoformat(timespec="seconds")


def _add_blocked(led, req_id, hours_ago, workspace_id=None):
    led.add_requirement(
        {
            "req_id": req_id,
            "title": f"stale card {req_id}",
            "status": "blocked",
            "workspace_id": workspace_id,
        }
    )
    if hours_ago:
        led.conn.execute(
            "UPDATE requirements SET updated_at = ? WHERE req_id = ?", (_iso(hours_ago), req_id)
        )
        led.conn.commit()


def _status(led, req_id):
    rows = led.rows("SELECT status FROM requirements WHERE req_id = ?", (req_id,))
    return rows[0]["status"] if rows else None


def _audits(led):
    return [
        dict(r)
        for r in led.rows("SELECT actor, action, entity, details_json FROM events WHERE action='req_requeued'")
    ]


class TestRequeueStaleBlocked(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._saved_env = os.environ.get("MOLT_WORKSPACE")

    def tearDown(self):
        if self._saved_env is None:
            os.environ.pop("MOLT_WORKSPACE", None)
        else:
            os.environ["MOLT_WORKSPACE"] = self._saved_env

    def test_stale_blocked_requeued_with_audit_and_counter(self):
        led = _make_ledger(self.tmp)
        try:
            _add_blocked(led, "REQ-STALE", hours_ago=7)
            out = scout.requeue_stale_blocked(led)
            self.assertEqual(out, ["REQ-STALE"])
            self.assertEqual(_status(led, "REQ-STALE"), "proposed")
            acts = _audits(led)
            self.assertEqual(len(acts), 1)
            self.assertEqual(acts[0]["actor"], "scout")
            details = json.loads(acts[0]["details_json"])
            self.assertEqual(details["retry"], 1)
            self.assertEqual(details["cap"], scout.DEFAULT_BLOCKED_REQUEUE_MAX)
            self.assertGreaterEqual(details["age_hours"], 6)
            counts = json.loads(led.get_meta(scout.BLOCKED_REQUEUE_COUNTS_KEY, "{}"))
            self.assertEqual(counts, {"REQ-STALE": 1})
        finally:
            led.close()

    def test_retry_cap_blocks_ping_pong(self):
        led = _make_ledger(self.tmp)
        try:
            _add_blocked(led, "REQ-CAP", hours_ago=10)
            self.assertEqual(scout.requeue_stale_blocked(led), ["REQ-CAP"])
            # steward blocks it again; second stale window must NOT requeue (cap=1)
            led.set_requirement_status("REQ-CAP", "blocked")
            led.conn.execute(
                "UPDATE requirements SET updated_at = ? WHERE req_id = ?", (_iso(9), "REQ-CAP")
            )
            led.conn.commit()
            self.assertEqual(scout.requeue_stale_blocked(led), [])
            self.assertEqual(_status(led, "REQ-CAP"), "blocked")
            self.assertEqual(len(_audits(led)), 1)
        finally:
            led.close()

    def test_fresh_blocked_untouched(self):
        led = _make_ledger(self.tmp)
        try:
            _add_blocked(led, "REQ-FRESH", hours_ago=1)
            self.assertEqual(scout.requeue_stale_blocked(led), [])
            self.assertEqual(_status(led, "REQ-FRESH"), "blocked")
        finally:
            led.close()

    def test_zero_hours_disables_feature(self):
        led = _make_ledger(self.tmp)
        try:
            led.conn.execute(
                "INSERT INTO settings(key, value, updated_by, updated_at) VALUES (?, '0', 'test', ?)",
                ("requirements.blocked_requeue_hours", _iso(0)),
            )
            led.conn.commit()
            _add_blocked(led, "REQ-OFF", hours_ago=100)
            self.assertEqual(scout.requeue_stale_blocked(led), [])
            self.assertEqual(_status(led, "REQ-OFF"), "blocked")
        finally:
            led.close()

    def test_workspace_isolation(self):
        led = _make_ledger(self.tmp)
        try:
            _add_blocked(led, "REQ-SELF", hours_ago=8)
            _add_blocked(led, "REQ-OTHER", hours_ago=8, workspace_id="nova-x")
            out = scout.requeue_stale_blocked(led)
            self.assertEqual(out, ["REQ-SELF"])
            self.assertEqual(_status(led, "REQ-OTHER"), "blocked")
            # a worker inside the other workspace requeues its own card only
            os.environ["MOLT_WORKSPACE"] = "nova-x"
            out2 = scout.requeue_stale_blocked(led)
            self.assertEqual(out2, ["REQ-OTHER"])
            self.assertEqual(_status(led, "REQ-SELF"), "proposed")
        finally:
            led.close()


if __name__ == "__main__":
    unittest.main()
