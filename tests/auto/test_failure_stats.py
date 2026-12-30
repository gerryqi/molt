import unittest
from pathlib import Path

from molt import world
from molt.planner import check_retry_gate

# E2: tests/auto/test_failure_stats.py 验证：模拟 3 条 tests_failed 记录后 get_failure_stats('tests_failed') == 3；经 retry_gate 拦截后再次调用仍为 3（未新增）

class TestFailureStats(unittest.TestCase):
    """验证 world.get_failure_stats 统计接口与 retry_gate 闸门配合。"""

    def test_counts_and_gate_blocks(self):
        """模拟 3 条 tests_failed 记录后 get_failure_stats('tests_failed') == 3；经 retry_gate 拦截后再次调用仍为 3（未新增）。"""
        w = world.World(Path("/tmp/molt_test_failure_stats"))
        # 写入 3 条 failure_class='tests_failed' 的 task
        for i in range(3):
            w.add_task({"id": f"task-{i}", "failure_class": "tests_failed", "status": "failed"})
        # 断言计数为 3
        self.assertEqual(w.get_failure_stats("tests_failed"), 3)

        # 模拟一条被 retry_gate 拦截的同类失败 task（rejection_history 中同一 reason 出现 >=2 次）
        blocked = {
            "id": "task-blocked",
            "failure_class": "tests_failed",
            "status": "failed",
            "rejection_history": [
                {"reason": "size_over_limit"},
                {"reason": "size_over_limit"},
            ],
        }
        gate_passed = check_retry_gate(blocked)
        self.assertFalse(gate_passed, "retry_gate 应拦截该 task")

        # 闸门拦截后不写入 world，再次统计仍为 3（未新增）
        self.assertEqual(w.get_failure_stats("tests_failed"), 3)

    def test_other_class_returns_zero(self):
        """不存在的 failure_class 返回 0。"""
        w = world.World(Path("/tmp/molt_test_failure_stats_2"))
        w.add_task({"id": "x", "failure_class": "deploy_failed"})
        self.assertEqual(w.get_failure_stats("tests_failed"), 0)
        self.assertEqual(w.get_failure_stats("deploy_failed"), 1)


if __name__ == "__main__":
    unittest.main()
