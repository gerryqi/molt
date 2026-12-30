import unittest

from molt import planner


class _FakeClient:
    def __init__(self, response):
        self._response = response

    def complete_json(self, system, user, **kwargs):
        return self._response


class TestPlannerSingleAcceptance(unittest.TestCase):
    def setUp(self):
        planner.LAST_REJECTED.clear()

    def _items(self):
        return [{
            "external_id": "github:test/repo#v1",
            "source": "github",
            "url": "https://github.com/test/repo/releases/tag/v1",
            "title": "repo release v1",
            "summary": "a self-iteration feature",
            "published": "2026-01-01",
        }]

    def test_single_acceptance_auto_pads_to_two(self):
        draft = {"requirements": [{
            "title": "Do a small thing",
            "source": "github",
            "source_url": "https://github.com/test/repo/releases/tag/v1",
            "motivation": "helps self-iteration",
            "acceptance": ["The small thing works correctly"],
            "change_points": ["src/molt/planner.py"],
            "priority": "medium",
            "node_id": "",
        }]}
        client = _FakeClient(draft)
        result = planner.generate_requirements(self._items(), client)
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["acceptance"]), 2)
        self.assertIn(
            "新增 tests/auto 下的 unittest 风格自动化测试覆盖该行为变更",
            result[0]["acceptance"],
        )

    def test_zero_acceptance_rejected(self):
        draft = {"requirements": [{
            "title": "No acceptance here",
            "source": "github",
            "source_url": "https://github.com/test/repo/releases/tag/v1",
            "motivation": "helps",
            "acceptance": [],
            "change_points": ["src/molt/planner.py"],
            "priority": "medium",
            "node_id": "",
        }]}
        client = _FakeClient(draft)
        result = planner.generate_requirements(self._items(), client)
        self.assertEqual(len(result), 0)
        rejected = [r for r in planner.LAST_REJECTED if r.get("title") == "No acceptance here"]
        self.assertTrue(len(rejected) >= 1)
        self.assertIn("too_few_acceptance", rejected[0]["reasons"])


if __name__ == "__main__":
    unittest.main()
