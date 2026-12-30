import unittest

from molt import planner, failure_review


class PreGateCheckTest(unittest.TestCase):
    """Cover pre_gate_check: at least 1 rejection hit + 1 pass-through."""

    def test_blocks_task_matching_review_rejected_keyword(self):
        """命中样例：task title 含已知 rejection keyword 时返回 (False, reason)。"""
        # Ensure the pattern exists in REJECTION_PATTERNS
        self.assertIn("review_rejected", failure_review.REJECTION_PATTERNS)
        keywords = failure_review.REJECTION_PATTERNS["review_rejected"]["keywords"]
        self.assertTrue(len(keywords) >= 1, "REJECTION_PATTERNS must have at least 1 keyword")
        hit_kw = str(keywords[0])
        task = {
            "title": hit_kw + " something",
            "motivation": "test motivation",
            "acceptance": ["some check"],
            "change_points": ["planner.py"],
        }
        result, reason = planner.pre_gate_check(task)
        self.assertFalse(result, "should be blocked")
        self.assertIsNotNone(reason)
        self.assertIn("review_rejected", reason)

    def test_passes_task_without_matching_keyword(self):
        """放行样例：task 不含任何 rejection keyword 时返回 (True, None)。"""
        task = {
            "title": "add caching layer for retrieval",
            "motivation": "reduce repeated computation in scout loop",
            "acceptance": ["retrieval cache returns identical results on second call"],
            "change_points": ["scout.py"],
        }
        result, reason = planner.pre_gate_check(task)
        self.assertTrue(result, "should be allowed through")
        self.assertIsNone(reason)

    def test_handles_missing_patterns_gracefully(self):
        """当 REJECTION_PATTERNS 为空或缺少 review_rejected 时不报错，正常放行。"""
        original = getattr(failure_review, "REJECTION_PATTERNS", None)
        try:
            failure_review.REJECTION_PATTERNS = {}
            task = {"title": "any task", "motivation": "", "acceptance": [], "change_points": []}
            result, reason = planner.pre_gate_check(task)
            self.assertTrue(result)
            self.assertIsNone(reason)
        finally:
            failure_review.REJECTION_PATTERNS = original


if __name__ == "__main__":
    unittest.main()
