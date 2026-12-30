"""Deterministic acceptance precheck (P2): 'add <path>' must appear in the diff."""

from __future__ import annotations

import unittest

from molt.acceptance_check import missing_new_paths, required_new_paths


class AcceptanceCheckTest(unittest.TestCase):
    def test_creation_path_is_required(self):
        acc = ["新增 tests/auto/test_deploy_threshold.py：构造低分候选并断言不切换"]
        self.assertEqual(required_new_paths(acc), ["tests/auto/test_deploy_threshold.py"])
        self.assertEqual(missing_new_paths(acc, ["src/molt/world.py"]), ["tests/auto/test_deploy_threshold.py"])
        self.assertEqual(missing_new_paths(acc, ["src/molt/world.py", "tests/auto/test_deploy_threshold.py"]), [])

    def test_existing_file_mention_without_verb_is_not_enforced(self):
        acc = ["src/molt/world.py 中部署决策读取候选版本与当前版本得分差值"]
        self.assertEqual(required_new_paths(acc), [])
        self.assertEqual(missing_new_paths(acc, ["src/molt/planner.py"]), [])

    def test_glob_and_second_clause_are_handled(self):
        acc = ["新增 tests/auto/test_*.py 覆盖阈值边界，不得改动 scripts/tasks.py"]
        self.assertEqual(required_new_paths(acc), ["tests/auto/test_*.py"])
        self.assertEqual(missing_new_paths(acc, ["tests/auto/test_x.py"]), [])
        self.assertEqual(missing_new_paths(acc, ["src/molt/world.py"]), ["tests/auto/test_*.py"])


if __name__ == "__main__":
    unittest.main()
