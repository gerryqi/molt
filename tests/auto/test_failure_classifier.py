"""Tests for failure_classifier module."""

import unittest

from molt.failure_classifier import classify_failure, FAILURE_REGISTRY, FALLBACK


class TestClassifyFailure(unittest.TestCase):
    def test_injection_chinese(self):
        self.assertEqual(classify_failure("检测到注入攻击"), "injection_suspicious")

    def test_injection_english(self):
        self.assertEqual(classify_failure("Possible injection detected"), "injection_suspicious")

    def test_rate_limit_chinese(self):
        self.assertEqual(classify_failure("触发限速机制"), "rate_limit_cooldown")

    def test_rate_limit_english(self):
        self.assertEqual(classify_failure("rate_limit exceeded"), "rate_limit_cooldown")

    def test_cooldown_keyword(self):
        self.assertEqual(classify_failure("cooldown period active"), "rate_limit_cooldown")

    def test_regression_chinese(self):
        self.assertEqual(classify_failure("归因分析失败"), "regression_attribution")

    def test_regression_english(self):
        self.assertEqual(classify_failure("regression detected in output"), "regression_attribution")

    def test_attribution_keyword(self):
        self.assertEqual(classify_failure("attribution replay failed"), "regression_attribution")

    def test_case_insensitive(self):
        self.assertEqual(classify_failure("INJECTION suspicious"), "injection_suspicious")
        self.assertEqual(classify_failure("Rate_Limit hit"), "rate_limit_cooldown")
        self.assertEqual(classify_failure("REGRESSION found"), "regression_attribution")

    def test_unknown_returns_fallback(self):
        self.assertEqual(classify_failure("some random error"), FALLBACK)

    def test_empty_string_returns_fallback(self):
        self.assertEqual(classify_failure(""), FALLBACK)

    def test_registry_has_three_categories(self):
        self.assertIn("injection_suspicious", FAILURE_REGISTRY)
        self.assertIn("rate_limit_cooldown", FAILURE_REGISTRY)
        self.assertIn("regression_attribution", FAILURE_REGISTRY)


if __name__ == "__main__":
    unittest.main()
