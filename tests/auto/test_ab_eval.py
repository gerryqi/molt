import json
import tempfile
import unittest
from pathlib import Path

from molt import ab_eval


class AbComparisonTest(unittest.TestCase):
    def test_report_written_and_reproducible(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "ab_report.json"
            first = ab_eval.run_ab(report_path=report)
            self.assertTrue(report.is_file())
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(data["task_set_id"], ab_eval.FIXED_TASK_SET_ID)
            self.assertIn("on_rate", data)
            self.assertIn("off_rate", data)
            self.assertGreater(data["on_rate"], data["off_rate"])
            self.assertGreater(first["on_rate"], first["off_rate"])
            second = ab_eval.run_ab(task_set_id=ab_eval.FIXED_TASK_SET_ID, report_path=report)
            self.assertEqual(second["on_rate"], first["on_rate"])
            self.assertEqual(second["off_rate"], first["off_rate"])
            self.assertEqual(second["task_set_id"], ab_eval.FIXED_TASK_SET_ID)

    def test_unknown_task_set_rejected(self) -> None:
        with self.assertRaises(ValueError):
            ab_eval.run_ab(task_set_id="missing-set")


if __name__ == "__main__":
    unittest.main()
