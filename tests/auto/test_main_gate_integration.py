"""Test that __main__.dispatch_tasks calls check_gate and skips violations."""
import unittest
from unittest.mock import patch


class TestMainGateIntegration(unittest.TestCase):

    def test_passing_task_enters_queue(self):
        from molt.__main__ import dispatch_tasks
        tasks = [{"title": "ok", "acceptance": ["x"], "change_points": ["y"]}]
        with patch("molt.__main__.check_gate", return_value=(True, "")):
            result = dispatch_tasks(tasks)
        self.assertEqual(len(result), 1)

    def test_failing_task_is_skipped(self):
        from molt.__main__ import dispatch_tasks
        tasks = [{"title": "bad", "acceptance": ["x"], "change_points": ["y"]}]
        with patch("molt.__main__.check_gate", return_value=(False, "path not whitelisted")):
            result = dispatch_tasks(tasks)
        self.assertEqual(len(result), 0)

    def test_mixed_tasks(self):
        from molt.__main__ import dispatch_tasks
        tasks = [
            {"title": "good", "acceptance": ["a"], "change_points": ["b"]},
            {"title": "bad", "acceptance": ["c"], "change_points": ["d"]},
            {"title": "good2", "acceptance": ["e"], "change_points": ["f"]},
        ]
        def side_effect(task):
            if "bad" in task["title"]:
                return (False, "violation detected")
            return (True, "")
        with patch("molt.__main__.check_gate", side_effect=side_effect):
            result = dispatch_tasks(tasks)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["title"], "good")
        self.assertEqual(result[1]["title"], "good2")

    def test_gate_failure_does_not_raise(self):
        from molt.__main__ import dispatch_tasks
        tasks = [{"title": "x", "acceptance": [], "change_points": ["src/molt/planner.py"]}]
        with patch("molt.__main__.check_gate", return_value=(False, "path not whitelisted")):
            result = dispatch_tasks(tasks)
        self.assertIsInstance(result, list)


if __name__ == "__main__":
    unittest.main()