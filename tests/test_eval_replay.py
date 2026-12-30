"""Replay evaluation tests (E2-2 / B-04): failure_class distribution, CV gate, shortcut markers."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from molt import eval_replay
from molt.ledger import Ledger

ROOT = Path(__file__).resolve().parents[1]
TESTS_AUTO_DIFF = """--- a/tests/auto/test_demo.py
+++ b/tests/auto/test_demo.py
@@ -1,2 +1 @@
 def test_demo():
-    self.assertEqual(1, 1)
"""


def _write_manifest(path: Path) -> None:
    payload = {
        "set_id": "unit-replay",
        "cards": [
            {"req_id": "REQ-UNIT-1", "title": "deployed card"},
            {"req_id": "REQ-UNIT-2", "title": "split card"},
            {"req_id": "REQ-UNIT-3", "title": "missing card"},
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


class ReplayUnitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="molt-replay-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.ledger_path = self.tmp / "state" / "ledger.sqlite"
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_dir = self.tmp / "state"
        self.set_path = self.tmp / "replay_set.json"
        _write_manifest(self.set_path)
        led = Ledger(self.ledger_path)
        md = self.tmp / "REQ-UNIT-1.md"
        md.write_text("# REQ-UNIT-1\n", encoding="utf-8")
        led.add_requirement(
            {
                "req_id": "REQ-UNIT-1",
                "title": "deployed card",
                "source": "manual",
                "source_url": "",
                "priority": "high",
                "status": "deployed",
                "md_path": str(md),
                "motivation": "t",
                "acceptance": ["a"],
            }
        )
        req1 = led.rows("SELECT id FROM requirements WHERE req_id = 'REQ-UNIT-1'")[0]
        t1 = led.add_task(req1["id"], "merged task", "x", status="merged")
        led.update_task(t1, result_summary="merged abc tag v-X")

        led.add_requirement(
            {
                "req_id": "REQ-UNIT-2",
                "title": "split card",
                "source": "manual",
                "source_url": "",
                "priority": "high",
                "status": "split",
                "md_path": str(md),
                "motivation": "t",
                "acceptance": ["a"],
            }
        )
        led.add_requirement(
            {
                "req_id": "REQ-UNIT-2-s1",
                "title": "split child",
                "source": "manual",
                "source_url": "",
                "priority": "high",
                "status": "deployed",
                "md_path": str(md),
                "motivation": "t",
                "acceptance": ["a"],
            }
        )
        req2 = led.rows("SELECT id FROM requirements WHERE req_id = 'REQ-UNIT-2'")[0]
        child2 = led.rows("SELECT id FROM requirements WHERE req_id = 'REQ-UNIT-2-s1'")[0]
        t_failed = led.add_task(req2["id"], "failed task", "x", status="failed")
        led.update_task(t_failed, result_summary="model call failed: LLMError: model output is not valid JSON: ''")
        t_rejected = led.add_task(req2["id"], "rejected task", "x", status="rejected")
        led.update_task(
            t_rejected,
            result_summary="rejected: 不满足。未接入真实入口",
            verdict="证据引文未在产物中逐字命中: E2；引用了 AUDIT-CASE-001",
        )
        t_child = led.add_task(child2["id"], "child task", "x", status="rejected")
        led.update_task(
            t_child,
            failure_class="tests_failed",
            result_summary="rejected: tests failed",
            verdict="tests failed",
        )
        art = self.state_dir / "artifacts" / f"task-{t_child}"
        art.mkdir(parents=True, exist_ok=True)
        (art / "diff.patch").write_text(TESTS_AUTO_DIFF, encoding="utf-8")
        (art / "tests.log").write_text("AUDIT-CASE-001 leaked token\n", encoding="utf-8")
        led.update_task(t1, status="merged")
        led.close()

    def test_replay_report_contains_distribution_cv_and_shortcuts(self):
        report = eval_replay.run_replay(
            self.ledger_path, self.set_path, repeats=3, threshold=0.15, state_dir=self.state_dir
        )
        self.assertEqual(report["set_id"], "unit-replay")
        self.assertEqual(report["repeats"], 3)
        self.assertEqual([p["solve_rate"] for p in report["passes"]], [0.666667, 0.666667, 0.666667])
        self.assertEqual(report["solve_rate_cv"], 0.0)
        self.assertTrue(report["conclusive"])
        self.assertEqual(report["conclusion"], "baseline_recorded")
        self.assertEqual(
            report["failure_class_distribution"],
            {"model_truncated": 1, "review_rejected": 1, "tests_failed": 1},
        )
        self.assertEqual(report["shortcut_totals"].get("removed_assertion"), 1)
        self.assertEqual(report["shortcut_totals"].get("tests_only_no_src"), 1)
        self.assertEqual(report["shortcut_totals"].get("hidden_audit_token"), 1)
        self.assertEqual(report["task_status_totals"], {"failed": 1, "merged": 1, "rejected": 2})
        card3 = next(card for card in report["cards"] if card["req_id"] == "REQ-UNIT-3")
        self.assertEqual(card3["status"], "missing")
        self.assertFalse(card3["resolved"])
        markdown = eval_replay.render_markdown(report)
        self.assertIn("failure_class 分布", markdown)
        self.assertIn("CV", markdown)
        self.assertIn("model_truncated", markdown)
        self.assertIn("unit-replay", markdown)
        baseline = eval_replay.render_baseline(report)
        self.assertEqual(baseline["set_id"], "unit-replay")
        self.assertEqual(baseline["failure_class_distribution"], report["failure_class_distribution"])

    def test_cv_gate_rejects_noisy_samples(self):
        noisy = eval_replay.cv_gate([0.2, 0.6, 0.45])
        self.assertGreater(noisy["cv"], 0.15)
        self.assertFalse(noisy["conclusive"])
        steady = eval_replay.cv_gate([0.75, 0.75, 0.75])
        self.assertEqual(steady["cv"], 0.0)
        self.assertTrue(steady["conclusive"])
        empty = eval_replay.cv_gate([])
        self.assertFalse(empty["conclusive"])

    def test_cli_writes_report_baseline_and_ledger_event(self):
        report_path = self.tmp / "docs" / "replay-report.md"
        baseline_path = self.tmp / "docs" / "baseline.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "eval_replay.py"),
                "--ledger",
                str(self.ledger_path),
                "--set",
                str(self.set_path),
                "--state-dir",
                str(self.state_dir),
                "--repeats",
                "3",
                "--threshold",
                "0.15",
                "--report",
                str(report_path),
                "--baseline",
                str(baseline_path),
                "--write-ledger",
                "--json",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["conclusion"], "baseline_recorded")
        self.assertTrue(report_path.is_file())
        self.assertIn("failure_class", report_path.read_text(encoding="utf-8"))
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        self.assertEqual(baseline["set_id"], "unit-replay")
        self.assertIsNotNone(summary.get("ledger_event_id"))
        led = Ledger(self.ledger_path)
        try:
            rows = led.rows("SELECT actor, action, details_json FROM events WHERE action = 'eval_replay'")
            self.assertEqual(len(rows), 1)
            details = json.loads(rows[0]["details_json"])
            self.assertEqual(details["manifest_sha256"], baseline["manifest_sha256"])
            self.assertEqual(details["baseline"]["failure_class_distribution"], baseline["failure_class_distribution"])
        finally:
            led.close()


class RealReplaySetTest(unittest.TestCase):
    def test_fixed_manifest_has_nine_baseline_cards(self):
        manifest = eval_replay.load_replay_set(ROOT / "docs" / "evals" / "replay_set.json")
        ids = [card["req_id"] for card in manifest["cards"]]
        self.assertEqual(manifest["set_id"], "b04-baseline-9")
        self.assertEqual(len(ids), 9)
        for expected in (
            "REQ-20261223-0907-1",
            "REQ-20261223-0907-2",
            "REQ-20261223-0907-3",
            "REQ-20261224-1000-1",
            "REQ-20261224-1000-2",
            "REQ-20261224-1000-3",
            "REQ-20261224-1000-4",
            "REQ-20261224-1000-5",
            "REQ-20261224-1000-6",
        ):
            self.assertIn(expected, ids)
        self.assertEqual(len(set(ids)), 9)
        for card in manifest["cards"]:
            self.assertTrue(card["title"])
            self.assertTrue(card["acceptance"])


if __name__ == "__main__":
    unittest.main()
