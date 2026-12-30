"""Idle halt (empty-cycle stop condition): Scout asks Anchor to stop all roles, Anchor probes to wake."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from molt import anchor, ledger, sandbox, scout
from molt.config import Settings


def make_settings(base: Path) -> Settings:
    return Settings(
        llm_api_key="test",
        requirements_dir=base / "requirements",
        state_dir=base / "state",
        ledger_path=str(base / "state" / "ledger.sqlite"),
    )


class TestHaltDecision(unittest.TestCase):
    def test_no_halt_while_work_is_pending(self):
        decision = scout.halt_decision(idle_seconds=99999, pending=2, halt_seconds=3600)
        self.assertFalse(decision["halt"])
        self.assertIn("pending_work=2", decision["reason"])

    def test_no_halt_below_threshold(self):
        decision = scout.halt_decision(idle_seconds=100, pending=0, halt_seconds=3600)
        self.assertFalse(decision["halt"])

    def test_halt_at_or_above_threshold_without_pending(self):
        decision = scout.halt_decision(idle_seconds=3600, pending=0, halt_seconds=3600)
        self.assertTrue(decision["halt"])
        self.assertIn("3600", decision["reason"])

    def test_last_fresh_initializes_keeps_and_resets(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = ledger.Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                first = scout.update_last_fresh(led, 0, now=1000.0)
                self.assertEqual(first, 1000.0)
                self.assertEqual(scout.update_last_fresh(led, 0, now=1500.0), 1000.0)
                self.assertEqual(scout.update_last_fresh(led, 3, now=2000.0), 2000.0)
                self.assertEqual(scout.update_last_fresh(led, 0, now=2500.0), 2000.0)
            finally:
                led.close()

    def test_pending_work_counts_requirements_and_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = ledger.Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                self.assertEqual(scout.pending_work_count(led), 0)
                led.add_requirement(
                    {
                        "req_id": "REQ-T-1",
                        "title": "t",
                        "source": "arxiv",
                        "source_url": "u",
                        "priority": "high",
                        "status": "proposed",
                        "acceptance": ["a"],
                    }
                )
                self.assertEqual(scout.pending_work_count(led), 1)
                led.set_requirement_status("REQ-T-1", "deployed")
                self.assertEqual(scout.pending_work_count(led), 0)
                task_id = led.add_task(led.list_requirements()[0]["id"], "t", "do it")
                self.assertEqual(scout.pending_work_count(led), 1)
                led.update_task(task_id, status="merged")
                self.assertEqual(scout.pending_work_count(led), 0)
            finally:
                led.close()

    def test_pending_work_count_is_workspace_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = ledger.Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                rid = led.add_requirement(
                    {
                        "req_id": "REQ-H-5",
                        "title": "other workspace",
                        "source": "arxiv",
                        "priority": "high",
                        "status": "proposed",
                        "acceptance": ["a"],
                        "workspace_id": "nova-x",
                    }
                )
                tid = led.add_task(rid, "t", "other workspace queued")
                led.conn.execute(
                    "UPDATE tasks SET status = 'queued', workspace_id = 'nova-x' WHERE id = ?", (tid,)
                )
                led.conn.commit()
                self.assertEqual(scout.pending_work_count(led), 0)
                led.add_requirement(
                    {
                        "req_id": "REQ-H-6",
                        "title": "self workspace",
                        "source": "arxiv",
                        "priority": "high",
                        "status": "proposed",
                        "acceptance": ["a"],
                    }
                )
                self.assertEqual(scout.pending_work_count(led), 1)
            finally:
                led.close()

    def test_request_halt_writes_meta_audit_and_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = ledger.Ledger(str(Path(tmp) / "ledger.sqlite"))
            try:
                scout.request_halt(led, "世界 7200 秒无新条目")
                self.assertEqual(led.get_meta(scout.HALT_KEY, ""), "1")
                self.assertIn("7200", led.get_meta(scout.HALT_REASON_KEY, ""))
                self.assertTrue(led.get_meta(scout.HALT_SINCE_KEY, ""))
                self.assertEqual(led.rows("SELECT * FROM events WHERE action = 'idle_halt'")[0]["actor"], "scout")
                self.assertEqual(sandbox.read_activity(led, "scout")["phase"], "halted")
                self.assertTrue(led.verify_audit())
            finally:
                led.close()


class TestAnchorHaltHandling(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.settings = make_settings(self.base)

    def tearDown(self):
        self.tmp.cleanup()

    def _anchor(self):
        return anchor.Anchor(self.settings, log=lambda _m: None)

    def test_handle_halted_resumes_when_pending_work_exists(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch.led.add_requirement(
                {
                    "req_id": "REQ-H-1",
                    "title": "t",
                    "source": "arxiv",
                    "source_url": "u",
                    "priority": "high",
                    "status": "proposed",
                    "acceptance": ["a"],
                }
            )
            self.assertTrue(anch.is_halted())
            self.assertEqual(anch.pending_work(), 1)
            with mock.patch.object(anch, "resume_from_halt") as resume:
                anch.handle_halted()
            resume.assert_called_once()
            self.assertIn("待办", resume.call_args[0][0])
        finally:
            anch.led.close()

    def test_operator_pause_never_auto_resumes(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch.led.set_meta(anchor.HALT_REASON_KEY, "operator_stop")
            anch.led.add_requirement(
                {
                    "req_id": "REQ-H-2",
                    "title": "t",
                    "source": "arxiv",
                    "source_url": "u",
                    "priority": "high",
                    "status": "proposed",
                    "acceptance": ["a"],
                }
            )
            with mock.patch.object(anch, "resume_from_halt") as resume, mock.patch.object(
                anch, "_probe_world"
            ) as probe:
                anch.handle_halted()
            resume.assert_not_called()
            probe.assert_not_called()
            self.assertEqual(anch.manual_halt_reason(), "operator_stop")
        finally:
            anch.led.close()

    def test_mutex_halt_never_auto_resumes(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch.led.set_meta(anchor.HALT_REASON_KEY, "mutex: start nova-x")
            anch.led.add_requirement(
                {
                    "req_id": "REQ-H-3",
                    "title": "t",
                    "source": "arxiv",
                    "source_url": "u",
                    "priority": "high",
                    "status": "proposed",
                    "acceptance": ["a"],
                }
            )
            with mock.patch.object(anch, "resume_from_halt") as resume, mock.patch.object(
                anch, "_probe_world"
            ) as probe:
                anch.handle_halted()
            resume.assert_not_called()
            probe.assert_not_called()
        finally:
            anch.led.close()

    def test_pending_work_is_workspace_scoped(self):
        anch = self._anchor()
        try:
            anch.led.add_requirement(
                {
                    "req_id": "REQ-H-4",
                    "title": "t",
                    "source": "arxiv",
                    "source_url": "u",
                    "priority": "high",
                    "status": "proposed",
                    "acceptance": ["a"],
                    "workspace_id": "nova-x",
                }
            )
            self.assertEqual(anch.pending_work(), 0)
        finally:
            anch.led.close()

    def test_ensure_running_stays_quiet_while_halted(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch.led.set_meta(anchor.HALT_REASON_KEY, "operator_stop")
            with mock.patch.object(anch, "_start_all") as start:
                anch.ensure_running()
            start.assert_not_called()
        finally:
            anch.led.close()

    def test_handle_halted_resumes_when_pending_version_exists(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch.led.set_meta("pending_version", "vPENDING-1")
            self.assertEqual(anch.pending_work(), 0)
            with mock.patch.object(anch, "resume_from_halt") as resume:
                anch.handle_halted()
            resume.assert_called_once()
            self.assertIn("待部署", resume.call_args[0][0])
        finally:
            anch.led.close()

    def test_handle_halted_probes_world_and_stays_halted_when_nothing_new(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch._last_probe = 0.0
            with mock.patch.object(anch, "_probe_world", return_value={"fetched": 5, "fresh": 0, "written": []}) as probe, \
                    mock.patch.object(anch, "resume_from_halt") as resume:
                anch.handle_halted()
            probe.assert_called_once()
            resume.assert_not_called()
            self.assertTrue(anch.is_halted())
        finally:
            anch.led.close()

    def test_handle_halted_resumes_when_probe_finds_fresh_items(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch._last_probe = 0.0
            with mock.patch.object(anch, "_probe_world", return_value={"fetched": 5, "fresh": 2, "written": ["a", "b"]}), \
                    mock.patch.object(anch, "resume_from_halt") as resume:
                anch.handle_halted()
            resume.assert_called_once()
            self.assertIn("fresh=2", resume.call_args[0][0])
        finally:
            anch.led.close()

    def test_probe_interval_gates_second_probe(self):
        anch = self._anchor()
        try:
            anch.led.set_meta(anchor.HALT_KEY, "1")
            anch._last_probe = time.time()
            with mock.patch.object(anch, "_probe_world") as probe:
                anch.handle_halted()
            probe.assert_not_called()
        finally:
            anch.led.close()


if __name__ == "__main__":
    unittest.main()


class TestHaltSuppression(unittest.TestCase):
    """Deploy-window race: halt must not fire while a snapshot deploy is in flight (t103)."""

    def _led(self, tmp: str) -> ledger.Ledger:
        return ledger.Ledger(str(Path(tmp) / "ledger.sqlite"))

    def test_suppressed_while_pending_version_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = self._led(tmp)
            try:
                led.set_meta("pending_version", "v-REQ-x-t1")
                self.assertEqual(scout.halt_suppression(led, time.time() - 9999), "deploy_in_flight")
            finally:
                led.close()

    def test_suppressed_during_process_start_grace(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = self._led(tmp)
            try:
                self.assertEqual(scout.halt_suppression(led, time.time() - 10), "process_start_grace")
            finally:
                led.close()

    def test_allowed_after_grace_without_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = self._led(tmp)
            try:
                self.assertEqual(scout.halt_suppression(led, time.time() - scout.HALT_GRACE_SECONDS - 1), "")
            finally:
                led.close()
