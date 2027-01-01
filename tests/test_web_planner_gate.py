"""F-023 planner side: web cards pass validation, frozen web paths are rejected, prompts mention web."""

from __future__ import annotations

import unittest

from molt import artisan, planner, sandbox, sizing, steward


class WebDraftGateTest(unittest.TestCase):
    def setUp(self):
        planner.LAST_REJECTED.clear()

    def test_web_draft_with_new_component_and_existing_file_passes(self):
        draft = (
            "在 `web/src/components/CostView.tsx` 新增 CostView 组件，复用 `web/src/components/ui.tsx` 的 Card，"
            "并新增 `web/src/components/CostView.test.tsx`"
        )
        self.assertTrue(planner.validate_draft(draft))
        self.assertEqual(planner.LAST_REJECTED, [])

    def test_frozen_and_readonly_web_paths_are_rejected(self):
        cases = (
            "修改 `web/package.json` 增加依赖",
            "修改 `web/src/components/LoginView.tsx` 的登录按钮",
            "修改 `web/src/components/OpsView.test.tsx` 的断言",
            "修改 `web/src/app/users/page.tsx` 的用户列表",
            "修改 `web/src/i18n/index.tsx` 的 t 实现",
            "修改 `web/src/app/Login/page.tsx` 的登录页",
        )
        for draft in cases:
            planner.LAST_REJECTED.clear()
            self.assertFalse(planner.validate_draft(draft), draft)
            self.assertTrue(planner.LAST_REJECTED, draft)

    def test_unknown_web_path_is_rejected(self):
        planner.LAST_REJECTED.clear()
        self.assertFalse(planner.validate_draft("新增 `web/src/unknown/Thing.tsx` 组件"))

    def test_non_web_draft_still_rejects_unknown_symbol(self):
        planner.LAST_REJECTED.clear()
        self.assertFalse(planner.validate_draft("实现 `TotallyMissingThing` 函数"))


class WebPromptTextTest(unittest.TestCase):
    def test_prompts_mention_the_console_test_glob(self):
        texts = (planner.PLANNER_SYSTEM, steward.STEWARD_PLAN_SYSTEM, steward.STEWARD_SPLIT_SYSTEM, artisan.ARTISAN_SYSTEM)
        for text in texts:
            self.assertIn("web/src/components", text)
            self.assertIn(sandbox.PATH_RULE_TEXT, text)

    def test_size_red_line_mentions_web_test(self):
        self.assertIn("web/src/components/*.test.tsx", sizing.SIZE_RED_LINE)
        self.assertIn("tests/auto/test_*.py", sizing.SIZE_RED_LINE)


if __name__ == "__main__":
    unittest.main()
