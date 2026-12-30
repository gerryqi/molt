"""Continuous supply loop: queue watermark, feedback throttle, backoff, disabled idle halt."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from molt import runtime_settings, scout
from molt.config import Settings
from molt.ledger import Ledger


class SupplyHelpersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-supply-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        state = self.tmp / "state"
        state.mkdir(parents=True, exist_ok=True)
        self.settings = Settings(
            repo_root=self.tmp,
            requirements_dir=self.tmp / "requirements",
            state_dir=state,
            ledger_path=str(state / "ledger.sqlite"),
        )
        self.led = Ledger(self.settings.ledger_path)
        self.addCleanup(self.led.close)

    def _add_req(self, req_id: str, status: str, workspace_id: str = "self") -> int:
        return self.led.add_requirement(
            {"req_id": req_id, "title": req_id, "status": status, "workspace_id": workspace_id}
        )

    def _add_task(self, rid: int, status: str, workspace_id: str = "self") -> None:
        tid = self.led.add_task(rid, "t", "i")
        self.led.conn.execute(
            "UPDATE tasks SET status = ?, workspace_id = ? WHERE id = ?", (status, workspace_id, tid)
        )
        self.led.conn.commit()

    def test_open_requirement_count_only_proposed_and_building(self):
        rid = self._add_req("REQ-1", "proposed")
        self._add_req("REQ-2", "building")
        self._add_req("REQ-3", "deployed")
        self._add_req("REQ-4", "blocked")
        self._add_task(rid, "queued")
        self.assertEqual(scout.open_requirement_count(self.led), 2)

    def test_open_requirement_count_is_workspace_scoped(self):
        self._add_req("REQ-X", "building", workspace_id="nova-temp-convert")
        self.assertEqual(scout.open_requirement_count(self.led), 0)
        self._add_req("REQ-S", "proposed")
        self.assertEqual(scout.open_requirement_count(self.led), 1)

    def test_reject_ratio_halves_queue_target(self):
        rid = self._add_req("REQ-1", "building")
        for i in range(5):
            self._add_task(rid, "merged" if i < 2 else "rejected")
        self.assertEqual(scout.effective_queue_target(self.led, 4), 4)  # 5 reviewed < 8
        for _ in range(5):
            self._add_task(rid, "rejected")
        self.assertEqual(scout.effective_queue_target(self.led, 4), 2)

    def test_reject_ratio_is_workspace_scoped(self):
        other = self._add_req("REQ-OTHER", "deployed", workspace_id="nova-temp-convert")
        for _ in range(10):
            self._add_task(other, "rejected", workspace_id="nova-temp-convert")
        self.assertEqual(scout.recent_reject_ratio(self.led), (0, 0.0))
        self.assertEqual(scout.effective_queue_target(self.led, 4), 4)
        self._add_req("REQ-SELF", "building")
        self.assertEqual(scout.recent_reject_ratio(self.led), (0, 0.0))
        self.assertEqual(scout.effective_queue_target(self.led, 4), 4)

    def test_supply_backoff_grows_and_caps(self):
        self.assertEqual(scout.supply_backoff(0, 1800), 60.0)
        self.assertEqual(scout.supply_backoff(1, 1800), 300.0)
        self.assertEqual(scout.supply_backoff(2, 1800), 1500.0)
        self.assertEqual(scout.supply_backoff(9, 1800), 1800.0)
        self.assertEqual(scout.supply_backoff(9, 600), 600.0)

    def test_defaults_keep_loop_alive_until_operator_pause(self):
        self.assertEqual(runtime_settings.BY_KEY["scout.idle_halt_seconds"]["default"], 0)
        self.assertEqual(runtime_settings.BY_KEY["scout.queue_target"]["default"], 4)
        self.assertEqual(runtime_settings.BY_KEY["scout.llm_reserve"]["default"], 30)
        self.assertEqual(scout.IDLE_HALT_SECONDS, 0)


if __name__ == "__main__":
    unittest.main()
