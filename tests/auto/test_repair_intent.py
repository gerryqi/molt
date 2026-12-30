import tempfile
import unittest
from pathlib import Path

from molt.planner import attach_repair_intent


class TestRepairIntent(unittest.TestCase):
    def test_evidence_kept_and_missing_unsupported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            existing = root / "src" / "molt" / "planner.py"
            existing.parent.mkdir(parents=True, exist_ok=True)
            existing.write_text("x = 1\n", encoding="utf-8")
            missing = root / "src" / "molt" / "ghost.py"
            self.assertFalse(missing.exists())
            diagnosis = (
                "需要修改 src/molt/planner.py:42 以及 src/molt/ghost.py:10 的逻辑"
            )
            workorder = {}
            attach_repair_intent(workorder, diagnosis, root)
            intent = workorder["repair_intent"]
            self.assertIn("src/molt/planner.py:42", intent["evidence"])
            self.assertIn("src/molt/ghost.py:10", intent["unsupported"])
            self.assertNotIn("src/molt/ghost.py:10", intent["evidence"])

    def test_no_references_no_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            workorder = {}
            attach_repair_intent(workorder, "没有任何文件引用", Path(td))
            intent = workorder["repair_intent"]
            self.assertEqual(intent["evidence"], [])
            self.assertEqual(intent["unsupported"], [])


if __name__ == "__main__":
    unittest.main()
