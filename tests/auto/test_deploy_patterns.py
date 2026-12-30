"""Tests for deploy failure pattern induction (REQ-20261230-0019-1-s1)."""
import unittest

from molt.world import induce_pattern, DEPLOY_PATTERNS


class TestInducePatternRaceCondition(unittest.TestCase):
    """Verify race_condition pattern is correctly identified."""

    def test_basic_race_detection(self):
        details = {"message": "concurrent access deadlock detected on lock resource"}
        result = induce_pattern(details)
        self.assertEqual(result["pattern_name"], "race_condition")
        self.assertEqual(result["severity"], "high")
        self.assertIn("scheduler", result["affected_components"])
        self.assertTrue(len(result["matched_keywords"]) >= 2)

    def test_thread_race(self):
        details = {"error": "thread safety violation in async pipeline", "component": "dispatch_queue"}
        result = induce_pattern(details)
        self.assertEqual(result["pattern_name"], "race_condition")
        self.assertGreater(result["confidence"], 0.0)


class TestInducePatternEnvDependency(unittest.TestCase):
    """Verify env_dependency pattern is correctly identified."""

    def test_missing_binary(self):
        details = {"message": "python3 not found in PATH environment"}
        result = induce_pattern(details)
        self.assertEqual(result["pattern_name"], "env_dependency")
        self.assertEqual(result["severity"], "medium")
        self.assertIn("shell", result["affected_components"])

    def test_executable_missing(self):
        details = {"error": "executable binary missing", "context": "environment variable unset"}
        result = induce_pattern(details)
        self.assertEqual(result["pattern_name"], "env_dependency")


class TestInducePatternStructure(unittest.TestCase):
    """Verify output structure conforms to acceptance criteria."""

    def test_output_has_required_keys(self):
        details = {"message": "config version mismatch detected"}
        result = induce_pattern(details)
        self.assertIn("pattern_name", result)
        self.assertIn("severity", result)
        self.assertIn("affected_components", result)
        self.assertIsInstance(result["affected_components"], list)

    def test_unknown_when_no_keywords_match(self):
        details = {"message": "something completely unrelated happened"}
        result = induce_pattern(details)
        self.assertEqual(result["pattern_name"], "unknown")
        self.assertEqual(result["severity"], "low")

    def test_empty_dict_returns_unknown(self):
        result = induce_pattern({})
        self.assertEqual(result["pattern_name"], "unknown")

    def test_at_least_two_patterns_defined(self):
        names = {p["pattern_name"] for p in DEPLOY_PATTERNS}
        self.assertIn("race_condition", names)
        self.assertIn("env_dependency", names)
        self.assertGreaterEqual(len(DEPLOY_PATTERNS), 2)


if __name__ == "__main__":
    unittest.main()