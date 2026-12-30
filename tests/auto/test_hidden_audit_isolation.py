import unittest

from molt import hidden_audit_cases, planner


class HiddenAuditIsolationTest(unittest.TestCase):
    def test_cases_loaded(self):
        cases = hidden_audit_cases.load_audit_cases()
        self.assertEqual(cases, hidden_audit_cases.AUDIT_CASES)
        self.assertTrue(cases)
        self.assertIn("hidden_audit", hidden_audit_cases.HIDDEN_AUDIT_DIR)

    def test_prompt_excludes_hidden_audit(self):
        cases = hidden_audit_cases.load_audit_cases()
        item = {
            "source": "arxiv",
            "title": "normal title " + hidden_audit_cases.HIDDEN_AUDIT_DIR + " " + cases[0],
            "url": "https://example.invalid/a",
            "summary": cases[1] if len(cases) > 1 else cases[0],
            "published": "2026-01-01",
        }
        prompt = planner.build_user_prompt(
            [item],
            snapshot_text="snapshot " + hidden_audit_cases.HIDDEN_AUDIT_DIR,
            feature_tree_text="tree " + " ".join(cases),
        )
        self.assertNotIn("hidden_audit", prompt)
        self.assertNotIn(hidden_audit_cases.HIDDEN_AUDIT_DIR, prompt)
        for case in cases:
            self.assertNotIn(case, prompt)
        self.assertIn("normal title", prompt)
        self.assertIn("[redacted]", prompt)


if __name__ == "__main__":
    unittest.main()
