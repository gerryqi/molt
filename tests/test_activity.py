"""Tests for role activity reporting."""

import tempfile
import unittest
from pathlib import Path

from molt import sandbox
from molt.ledger import Ledger


class TestActivity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.led = Ledger(str(Path(self.tmp.name) / "ledger.sqlite"))

    def tearDown(self):
        self.led.close()
        self.tmp.cleanup()

    def test_set_and_read_activity(self):
        self.assertIsNone(sandbox.read_activity(self.led, "artisan"))
        sandbox.set_activity(
            self.led,
            "artisan",
            "任务 #5 第 1 次尝试：调用 LLM 生成代码改动",
            detail="REQ-1 示例",
            phase="llm",
            task_id=5,
            req_id="REQ-1",
        )
        data = sandbox.read_activity(self.led, "artisan")
        self.assertEqual(data["doing"], "任务 #5 第 1 次尝试：调用 LLM 生成代码改动")
        self.assertEqual(data["phase"], "llm")
        self.assertEqual(data["task_id"], 5)
        self.assertEqual(data["req_id"], "REQ-1")
        self.assertGreaterEqual(data["age"], 0)
        self.assertRegex(data["at"], r"^\d{2}:\d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
