"""F-023: the self profile may edit the console (web/src) but not its config, tests or auth UI."""

from __future__ import annotations

import unittest

from molt import sandbox, workspace


class WebPolicyTest(unittest.TestCase):
    def test_console_source_files_are_editable(self):
        for path in (
            "web/src/components/RequirementsView.tsx",
            "web/src/lib/api.ts",
            "web/src/app/requirements/page.tsx",
            "web/src/i18n/zh-CN.json",
            "web/src/i18n/en.json",
        ):
            sandbox._check_path(path, is_new=False)

    def test_new_console_files_follow_the_patterns(self):
        for path in (
            "web/src/components/CostView.tsx",
            "web/src/components/CostView.test.tsx",
            "web/src/lib/chart.ts",
            "web/src/app/cost/page.tsx",
        ):
            sandbox._check_path(path, is_new=True)

    def test_config_and_auth_console_files_stay_frozen(self):
        frozen = (
            "web/package.json",
            "web/package-lock.json",
            "web/next.config.mjs",
            "web/tsconfig.json",
            "web/eslint.config.mjs",
            "web/playwright.config.ts",
            "web/vitest.config.ts",
            "web/src/i18n/index.tsx",
            "web/src/components/LoginView.tsx",
            "web/src/lib/AuthContext.tsx",
            "web/src/test/render.tsx",
            "web/e2e/home.spec.ts",
            "web/src/app/login/page.tsx",
            "web/src/app/users/page.tsx",
            "web/src/app/menus/page.tsx",
        )
        for path in frozen:
            with self.assertRaises(sandbox.RuleError, msg=path):
                sandbox._check_path(path, is_new=False)

    def test_existing_web_tests_are_read_only(self):
        for path in ("web/src/components/OpsView.test.tsx", "web/src/lib/format.test.ts", "web/src/i18n/i18n.test.ts"):
            with self.assertRaises(sandbox.RuleError, msg=path):
                sandbox._check_path(path, is_new=False)

    def test_path_rule_text_mentions_the_console(self):
        text = sandbox.PATH_RULE_TEXT
        self.assertIn("web/src/components/", text)
        self.assertIn("tests/auto/test_*.py", text)
        self.assertIn("evaluation/", text)

    def test_self_profile_carries_the_console_policy(self):
        prof = workspace.current()
        self.assertEqual(prof.editable_prefixes, workspace.SELF_EDITABLE_PREFIXES)
        self.assertEqual(prof.readonly_patterns, workspace.SELF_READONLY_PATTERNS)
        for path in ("web/package.json", "web/src/components/LoginView.tsx", "web/src/i18n/index.tsx"):
            self.assertIn(path, workspace.SELF_FROZEN)

    def test_case_and_trailing_dot_variants_do_not_bypass_the_policy(self):
        variants = (
            "web/src/app/Login/page.tsx",
            "web/src/app/Menus/page.tsx",
            "web/src/components/loginview.tsx",
            "web/src/lib/authcontext.tsx",
            "web/src/i18n/Index.tsx",
            "web/src/components/OpsView.Test.tsx",
            "web/src/components/LoginView.tsx.",
            "web/src/app/login./page.tsx",
        )
        for path in variants:
            with self.assertRaises(sandbox.RuleError, msg=path):
                sandbox._check_path(path, is_new=False)


if __name__ == "__main__":
    unittest.main()
