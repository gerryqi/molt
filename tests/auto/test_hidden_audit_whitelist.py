import unittest

from molt import world


class TestHiddenAuditWhitelist(unittest.TestCase):
    def test_doc_text_exists(self):
        doc = world.__doc__ or ""
        self.assertIn("自我修改不得读取或修改隐藏审计集", doc)
        self.assertIn("diff 白名单", doc)

    def test_hidden_audit_paths_rejected(self):
        examples = [
            "evaluation/hidden_audit/case_001.py",
            "evaluation/hidden_audit/sub/cases.json",
            "evaluation/audit_hidden/secret.json",
            "./evaluation/hidden_audit/case_002.py",
        ]
        for path in examples:
            self.assertFalse(world.is_path_whitelisted(path), path)
        for prefix in world.HIDDEN_AUDIT_PREFIXES:
            self.assertFalse(world.is_path_whitelisted(prefix + "x"), prefix)

    def test_src_molt_paths_accepted(self):
        for path in ("src/molt/world.py", "src/molt/scout.py", "./src/molt/planner.py"):
            self.assertTrue(world.is_path_whitelisted(path), path)

    def test_other_paths_rejected(self):
        for path in ("docs/readme.md", "evaluation/visible/case.py", "", None):
            self.assertFalse(world.is_path_whitelisted(path), str(path))


if __name__ == "__main__":
    unittest.main()
