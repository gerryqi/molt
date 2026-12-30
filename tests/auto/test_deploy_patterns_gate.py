"""Tests for verify_deploy gate in planner deploy flow."""

import unittest
from unittest.mock import patch, MagicMock, ANY

from molt.planner import DeployBlockedError, verify_deploy


class TestVerifyDeployGate(unittest.TestCase):

    @patch("molt.planner.verify_release", return_value=(False, ["race_condition in module X"]))
    def test_raises_deploy_blocked_error_on_failure(self, mock_vr):
        """verify_deploy raises DeployBlockedError when verify_release returns (False, reasons)."""
        context = {"component": "X", "env": "staging"}
        with self.assertRaises(DeployBlockedError) as cm:
            verify_deploy(context)
        self.assertIn("race_condition in module X", cm.exception.reasons)
        mock_vr.assert_called_once_with(ANY, context)

    @patch("molt.planner.verify_release", return_value=(True, []))
    def test_passes_on_success(self, mock_vr):
        """verify_deploy completes silently when verify_release passes."""
        context = {"component": "Y"}
        verify_deploy(context)
        mock_vr.assert_called_once_with(ANY, context)

    @patch("molt.planner.verify_release", return_value=(False, ["env_dependency missing DEPLOY_TOKEN"]))
    def test_records_reason_to_ledger(self, mock_vr):
        """verify_deploy calls ledger.audit with failure reasons on block."""
        ledger = MagicMock()
        context = {"env": "prod"}
        with self.assertRaises(DeployBlockedError):
            verify_deploy(context, ledger=ledger)
        ledger.audit.assert_called_once_with(
            "planner", "deploy_blocked", "planner:deploy",
            {"reasons": ["env_dependency missing DEPLOY_TOKEN"]},
        )

    @patch("molt.planner.verify_release", return_value=(False, ["race_condition"]))
    def test_error_message_contains_reasons(self, mock_vr):
        """DeployBlockedError str representation includes all reasons."""
        with self.assertRaises(DeployBlockedError) as cm:
            verify_deploy({"x": 1})
        self.assertIn("race_condition", str(cm.exception))

    @patch("molt.planner.verify_release", return_value=(False, ["a", "b"]))
    def test_multiple_reasons_all_in_error(self, mock_vr):
        """All failure reasons are preserved in the exception."""
        with self.assertRaises(DeployBlockedError) as cm:
            verify_deploy({"k": "v"})
        self.assertEqual(cm.exception.reasons, ["a", "b"])

    @patch("molt.planner.verify_release", return_value=(True, []))
    def test_no_ledger_call_on_success(self, mock_vr):
        """When verify passes, no audit is recorded."""
        ledger = MagicMock()
        verify_deploy({"x": 1}, ledger=ledger)
        ledger.audit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
