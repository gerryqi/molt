"""Deterministic failure taxonomy tests (B-04)."""

from __future__ import annotations

import unittest

from molt import failure_taxonomy


class ClassifyReasonTest(unittest.TestCase):
    def test_maps_representative_historical_reasons(self):
        cases = [
            ("model call failed: LLMError: model output is not valid JSON: ''", "model_truncated"),
            ("model call failed: LLMError: output truncated (finish_reason=length)", "model_truncated"),
            ("new file path not allowed: evaluation/hidden_audit/__init__.py", "rules_rejected"),
            ("change too large: 236 lines > 220", "rules_rejected"),
            ("path is frozen: src/molt/steward.py", "rules_rejected"),
            ("tests failed", "tests_failed"),
            ("rejected: 不满足。仅新增独立函数，未接入真实入口", "review_rejected"),
            ("证据引文未在产物中逐字命中: E2；满足全部验收标准", "review_rejected"),
            ("LLM budget exhausted", "budget_exhausted"),
            ("deploy failed for v-REQ-1-t3; rolling back to v0", "deploy_failed"),
            ("", "review_rejected"),
        ]
        for reason, expected in cases:
            with self.subTest(reason=reason[:40]):
                self.assertEqual(failure_taxonomy.classify(reason), expected)
                self.assertIn(expected, failure_taxonomy.FAILURE_CLASSES)

    def test_classify_task_priority_and_structured_signals(self):
        self.assertEqual(
            failure_taxonomy.classify_task("model call failed: invalid json", tests_ok=False),
            "model_truncated",
        )
        self.assertEqual(
            failure_taxonomy.classify_task("checks failed", tests_ok=False),
            "tests_failed",
        )
        self.assertEqual(
            failure_taxonomy.classify_task("whatever happened", tests_ok=False),
            "tests_failed",
        )
        self.assertEqual(
            failure_taxonomy.classify_task("rejected", guard_markers=["removed_assertion"]),
            "gate_rejected",
        )
        self.assertEqual(
            failure_taxonomy.classify_task("rejected", gate_failed=True),
            "gate_rejected",
        )
        for reason, expected in (
            ("证明门拒绝: proof test already passes on base: tests/auto/test_x.py", "gate_rejected"),
            ("Web 门拒绝: web static gate: cjk=['web/src/components/CostView.tsx: 费用']", "gate_rejected"),
            ("第二意见拒绝: 断言被弱化", "gate_rejected"),
        ):
            self.assertEqual(failure_taxonomy.classify(reason), expected, reason)
            self.assertEqual(failure_taxonomy.classify_task(reason, tests_ok=True), expected, reason)
        self.assertEqual(
            failure_taxonomy.classify_task("rejected", recheck_failed=True),
            "review_rejected",
        )
        self.assertEqual(
            failure_taxonomy.classify_task("rejected", regression_failed=["test_x.T.test_ok"]),
            "review_rejected",
        )
        self.assertEqual(
            failure_taxonomy.classify_task("LLM budget exhausted", tests_ok=False),
            "budget_exhausted",
        )
        self.assertEqual(
            failure_taxonomy.classify_task("deploy failed", tests_ok=False),
            "deploy_failed",
        )

    def test_failure_class_membership(self):
        for name in failure_taxonomy.FAILURE_CLASSES:
            self.assertTrue(failure_taxonomy.is_failure_class(name))
        self.assertFalse(failure_taxonomy.is_failure_class(""))
        self.assertFalse(failure_taxonomy.is_failure_class("unknown"))


if __name__ == "__main__":
    unittest.main()
