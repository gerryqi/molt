import unittest
from unittest.mock import patch, MagicMock

from src.molt import planner


class TestPlannerGuardIntegration(unittest.TestCase):

    def _build_draft(self, title="Add feature X"):
        return {
            "title": title,
            "acceptance": ["automated test covers the behavior"],
            "change_points": ["planner.py"],
            "source": "github",
            "source_url": "https://example.com",
            "motivation": "a useful improvement",
            "priority": "medium",
        }

    def _run_generate(self, guard_result):
        draft = self._build_draft()
        items = [{"title": "src", "url": "https://example.com", "source": "github"}]
        client = MagicMock()
        client.complete_json.return_value = {"requirements": [draft]}
        with patch.object(planner.guard, "check_plan", return_value=guard_result), \
             patch.object(planner.review_gate, "check_task", return_value=(True, None)), \
             patch.object(planner, "pre_gate_check", return_value=(True, None)):
            return planner.generate_requirements(items, client)

    def test_blocked_by_guard(self):
        """Task matching guard failure pattern is excluded from results."""
        result = self._run_generate(True)
        self.assertEqual(result, [])

    def test_normal_task_passes_guard(self):
        """Task not matching guard pattern appears without blocked status."""
        result = self._run_generate(False)
        self.assertTrue(len(result) >= 1)
        self.assertNotEqual(result[0].get("status"), "blocked_by_guard")

    def test_guard_check_plan_called(self):
        """guard.check_plan is invoked for every task reaching the gate stage."""
        draft = self._build_draft()
        items = [{"title": "src", "url": "https://example.com", "source": "github"}]
        client = MagicMock()
        client.complete_json.return_value = {"requirements": [draft]}
        with patch.object(planner.guard, "check_plan", return_value=False) as mock_check, \
             patch.object(planner.review_gate, "check_task", return_value=(True, None)), \
             patch.object(planner, "pre_gate_check", return_value=(True, None)):
            planner.generate_requirements(items, client)
        mock_check.assert_called()


if __name__ == "__main__":
    unittest.main()
