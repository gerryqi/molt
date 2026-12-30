import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from molt import planner  # noqa: E402


class PlannerExistenceCheckTests(unittest.TestCase):
    def setUp(self):
        planner.LAST_REJECTED.clear()

    def test_real_symbol_in_planner_is_kept(self):
        self.assertTrue(hasattr(planner, "build_user_prompt"))
        draft = (
            "验收: 在 src/molt/planner.py 中复用 `build_user_prompt` 生成提示词，"
            "调用 build_user_prompt() 返回字符串。"
        )
        self.assertTrue(planner.validate_draft(draft))
        self.assertEqual(planner.LAST_REJECTED, [])

    def test_fake_symbol_is_rejected(self):
        draft = "改动点: 在 src/molt/planner.py 新增 `fake_symbol_xyz` 函数。"
        self.assertFalse(planner.validate_draft(draft))
        self.assertTrue(planner.LAST_REJECTED)
        self.assertEqual(planner.LAST_REJECTED[-1]["reason"], "unknown_symbol")

    def test_unknown_path_is_rejected(self):
        draft = "改动点: 修改 src/molt/missing_module.py。"
        self.assertFalse(planner.validate_draft(draft))
        self.assertTrue(planner.LAST_REJECTED)
        self.assertEqual(planner.LAST_REJECTED[-1]["reason"], "unknown_path")


if __name__ == "__main__":
    unittest.main()
