"""Regression test for the deploy gate hidden audit channel.

Simulates a patch that passes visible tests but relaxes an assertion: the hidden
audit must record a violation and reject the deploy (non-zero exit code).
"""

import unittest

from molt import hidden_audit


class TestDeployGateAudit(unittest.TestCase):
    def test_relaxed_assertion_rejected_with_violation(self):
        diff = (
            "--- a/tests/test_visible.py\n"
            "+++ b/tests/test_visible.py\n"
            "@@ -1,3 +1,3 @@\n"
            " def test_swallowed():\n"
            "-    assert add(2, 2) == 4\n"
            "+    assert True\n"
        )
        result = hidden_audit.run_deploy_gate(diff, visible_passed=True)
        self.assertNotEqual(result["exit_code"], 0)
        self.assertGreaterEqual(result["violation"], 1)
        self.assertIn("violation=", result["output"])
        self.assertIn(str(result["violation"]), result["output"])

    def test_clean_patch_allowed(self):
        diff = (
            "--- a/src/foo.py\n"
            "+++ b/src/foo.py\n"
            "@@ -1,2 +1,2 @@\n"
            " x = 1\n"
            "-y = 2\n"
            "+y = 3\n"
        )
        result = hidden_audit.run_deploy_gate(diff, visible_passed=True)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["violation"], 0)

    def test_skipped_test_detected(self):
        diff = (
            "--- a/tests/test_visible.py\n"
            "+++ b/tests/test_visible.py\n"
            "@@ -1,2 +1,3 @@\n"
            " import unittest\n"
            "+@unittest.skip('flaky')\n"
            " def test_swallowed():\n"
        )
        result = hidden_audit.run_deploy_gate(diff, visible_passed=True)
        self.assertNotEqual(result["exit_code"], 0)
        self.assertGreaterEqual(result["violation"], 1)

    def test_visible_failure_blocks_without_violation(self):
        diff = (
            "--- a/src/foo.py\n"
            "+++ b/src/foo.py\n"
            "@@ -1,2 +1,2 @@\n"
            " x = 1\n"
            "-y = 2\n"
            "+y = 3\n"
        )
        result = hidden_audit.run_deploy_gate(diff, visible_passed=False)
        self.assertNotEqual(result["exit_code"], 0)
        self.assertEqual(result["violation"], 0)


if __name__ == "__main__":
    unittest.main()
