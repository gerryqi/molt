"""Tests for the size gate: oversized requirements get split into small step requirements."""

import tempfile
import unittest
from pathlib import Path

from molt import planner, sandbox, sizing, steward
from molt.config import Settings
from molt.ledger import Ledger


class FakeSplitClient:
    def __init__(self, steps=None, fail=False):
        self.steps = steps
        self.fail = fail
        self.calls = 0

    def complete_json(self, system, user, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("llm down")
        return {"steps": self.steps}


class TestSizing(unittest.TestCase):
    def test_small_requirement_not_split(self):
        req = {"req_id": "R1", "title": "t", "source": "arxiv", "acceptance": ["a", "b"], "change_points": ["c1", "c2"]}
        self.assertFalse(sizing.needs_split(req))
        self.assertFalse(sizing.size_report(req)["big"])

    def test_big_requirement_flagged(self):
        req = {"req_id": "R2", "title": "t", "source": "arxiv", "acceptance": ["a", "b", "c"], "change_points": ["c1"]}
        report = sizing.size_report(req)
        self.assertTrue(report["big"])
        self.assertIn("验收标准 3 > 2", report["reasons"])
        self.assertTrue(sizing.needs_split(req))
        req2 = {"req_id": "R3", "title": "t", "source": "arxiv", "acceptance": ["a"], "change_points": ["1", "2", "3"]}
        self.assertTrue(sizing.needs_split(req2))

    def test_split_children_never_resplit(self):
        child = {"req_id": "R2-s1", "title": "t", "source": "split:R2", "acceptance": ["a", "b", "c"], "change_points": []}
        self.assertFalse(sizing.needs_split(child))

    def test_requirement_markdown_has_size_red_line(self):
        md = planner.render_markdown({"title": "T", "acceptance": ["a"], "change_points": [], "priority": "high"}, "REQ-X")
        self.assertIn("规模红线", md)
        self.assertIn("150", md)


class TestSplitRequirement(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.state = self.repo / "state"
        self.state.mkdir()
        self.settings = Settings(
            llm_base_url="http://x",
            llm_model="fake",
            llm_api_key="test",
            repo_root=self.repo,
            requirements_dir=self.repo / "requirements",
            state_dir=self.state,
            ledger_path=str(self.state / "ledger.sqlite"),
        )
        self.led = Ledger(self.settings.ledger_path)
        self.led.add_requirement(
            {
                "req_id": "REQ-BIG",
                "title": "大需求",
                "source": "arxiv",
                "priority": "high",
                "status": "proposed",
                "node_id": "F-003",
                "motivation": "m",
                "acceptance": ["a1", "a2", "a3", "a4", "a5"],
                "change_points": ["c1", "c2", "c3"],
            }
        )
        self.led.add_requirement(
            {
                "req_id": "REQ-SMALL",
                "title": "小需求",
                "source": "arxiv",
                "priority": "high",
                "status": "proposed",
                "node_id": "F-003",
                "motivation": "m",
                "acceptance": ["a1", "a2"],
                "change_points": ["c1"],
            }
        )
        self.big = [r for r in self.led.list_requirements() if r["req_id"] == "REQ-BIG"][0]

    def tearDown(self):
        self.led.close()
        self.tmp.cleanup()

    def test_split_creates_small_children_and_marks_parent(self):
        steps = [
            {"title": "第一步 A", "motivation": "m1", "acceptance": ["x1", "x2"], "change_points": ["c1"], "priority": "high"},
            {"title": "第二步 B", "motivation": "m2", "acceptance": ["y1"], "change_points": ["c2"], "priority": "medium"},
        ]
        client = FakeSplitClient(steps=steps)
        logs = []
        children = steward.split_requirement(self.settings, self.repo, self.led, self.big, client, logs.append)
        self.assertEqual(children, ["REQ-BIG-s1", "REQ-BIG-s2"])
        reqs = {r["req_id"]: r for r in self.led.list_requirements()}
        self.assertEqual(reqs["REQ-BIG"]["status"], "split")
        child = reqs["REQ-BIG-s1"]
        self.assertEqual(child["status"], "proposed")
        self.assertEqual(child["source"], "split:REQ-BIG")
        self.assertEqual(child["node_id"], "F-003")
        self.assertLessEqual(len(child["acceptance"]), sizing.MAX_ACCEPTANCE)
        self.assertTrue(Path(child["md_path"]).is_file())
        self.assertIn("规模红线", Path(child["md_path"]).read_text(encoding="utf-8"))
        self.assertFalse(sizing.needs_split(child))
        # small requirement still pickable, big one no longer proposed
        picked = steward.pick_next_requirement(self.led)
        self.assertNotEqual(picked["req_id"], "REQ-BIG")

    def test_split_fallback_when_llm_fails(self):
        client = FakeSplitClient(fail=True)
        children = steward.split_requirement(self.settings, self.repo, self.led, self.big, client, lambda _m: None)
        self.assertEqual(len(children), 1)
        child = [r for r in self.led.list_requirements() if r["req_id"] == children[0]][0]
        self.assertEqual(len(child["acceptance"]), 1)
        self.assertFalse(sizing.needs_split(child))
        self.assertEqual(len(self.led.rows("SELECT * FROM events WHERE action LIKE 'requirement_split%'")), 2)

    def test_sandbox_budget_tightened(self):
        # candidate budget stays above the card budget (sizing.MAX_LINES); 260/5 is what a
        # console change needs (component + new test + two i18n dictionaries) -- see ADR 0008.
        self.assertLessEqual(sandbox.MAX_LINES, 260)
        self.assertGreaterEqual(sandbox.MAX_LINES, sizing.MAX_LINES)
        self.assertLessEqual(sandbox.MAX_FILES, 5)


if __name__ == "__main__":
    unittest.main()
