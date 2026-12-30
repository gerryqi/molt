import unittest
from pathlib import Path

from molt import planner, sandbox


FROZEN = [Path(str(p)).name for p in getattr(sandbox, "FROZEN_FILES", ()) if str(p)]

ITEMS = [
    {"source": "arxiv", "url": "https://arxiv.org/abs/1234.5678", "title": "t", "summary": "s"},
    {"source": "github", "url": "https://github.com/x/y/releases/v1", "title": "t2", "summary": "s2"},
]


class FakeClient:
    def __init__(self, requirements):
        self._requirements = requirements

    def complete_json(self, *args, **kwargs):
        return {"requirements": self._requirements}

    def snapshot(self):
        return {}


class PlannerGateTest(unittest.TestCase):
    def _draft(self, **overrides):
        base = {
            "title": "合规草稿",
            "node_id": "",
            "source": "arxiv",
            "source_url": ITEMS[0]["url"],
            "motivation": "m",
            "acceptance": ["a1", "a2"],
            "change_points": ["c1"],
            "priority": "medium",
        }
        base.update(overrides)
        return base

    def _reasons(self):
        return " ".join(planner.LAST_REJECTED[0]["reasons"])

    def test_valid_draft_kept(self):
        result = planner.generate_requirements(ITEMS, FakeClient([self._draft()]))
        self.assertEqual(len(result), 1)
        self.assertEqual(planner.LAST_REJECTED, [])

    def test_size_over_dropped(self):
        drafts = [self._draft(title="超限", acceptance=["a1", "a2", "a3"])]
        result = planner.generate_requirements(ITEMS, FakeClient(drafts))
        self.assertEqual(result, [])
        self.assertTrue(planner.LAST_REJECTED)
        self.assertIn("size_over_limit", self._reasons())

    def test_source_mismatch_dropped(self):
        drafts = [self._draft(title="来源不一致", source="arxiv", source_url=ITEMS[1]["url"])]
        result = planner.generate_requirements(ITEMS, FakeClient(drafts))
        self.assertEqual(result, [])
        self.assertTrue(planner.LAST_REJECTED)
        self.assertIn("source_mismatch", self._reasons())

    @unittest.skipUnless(FROZEN, "no frozen kernel files")
    def test_frozen_basename_dropped(self):
        name = FROZEN[0]
        drafts = [self._draft(title="冻结文件", acceptance=[f"修改 {name} 的行为", "a2"])]
        result = planner.generate_requirements(ITEMS, FakeClient(drafts))
        self.assertEqual(result, [])
        self.assertTrue(planner.LAST_REJECTED)
        self.assertIn(name, self._reasons())

    def test_non_writable_dir_dropped(self):
        drafts = [self._draft(title="不可写路径", change_points=["更新 evaluation/foo.json"])]
        result = planner.generate_requirements(ITEMS, FakeClient(drafts))
        self.assertEqual(result, [])
        self.assertTrue(planner.LAST_REJECTED)
        self.assertIn("evaluation/", self._reasons())

    def test_last_rejected_cleared_each_call(self):
        planner.generate_requirements(ITEMS, FakeClient([self._draft(title="超限", acceptance=["a1", "a2", "a3"])]))
        self.assertTrue(planner.LAST_REJECTED)
        planner.generate_requirements(ITEMS, FakeClient([self._draft()]))
        self.assertEqual(planner.LAST_REJECTED, [])


if __name__ == "__main__":
    unittest.main()
