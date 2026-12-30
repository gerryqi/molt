import unittest
from src.molt.planner import check_gate


class TestCheckGate(unittest.TestCase):

    def test_valid_task_passes(self):
        spec = {"acceptance": ["新增函数返回正确值", "测试文件覆盖该行为"]}
        ok, reason = check_gate(spec)
        self.assertTrue(ok)
        self.assertIsNone(reason)

    def test_missing_acceptance_blocked(self):
        spec = {"title": "some task"}
        ok, reason = check_gate(spec)
        self.assertFalse(ok)
        self.assertIn("missing_acceptance", reason)

    def test_empty_acceptance_blocked(self):
        spec = {"acceptance": []}
        ok, reason = check_gate(spec)
        self.assertFalse(ok)
        self.assertIn("missing_acceptance", reason)

    def test_non_writable_path_blocked(self):
        for bad in ("docs/", "scripts/", "evaluation/", "configs/"):
            spec = {"acceptance": [f"写入 {bad}test.md"]}
            ok, reason = check_gate(spec)
            self.assertFalse(ok)
            self.assertIn("non_writable_path", reason)

    def test_writable_path_allowed(self):
        spec = {"acceptance": ["在 src/molt/planner.py 新增函数"]}
        ok, reason = check_gate(spec)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
