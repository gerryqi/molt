import unittest
from molt.planner import check_failure_class_coverage


class TestCheckFailureClassCoverage(unittest.TestCase):
    def test_unclassified_returns_false(self):
        self.assertFalse(check_failure_class_coverage("(未分类)"))

    def test_classified_returns_true(self):
        self.assertTrue(check_failure_class_coverage("timeout"))
        self.assertTrue(check_failure_class_coverage("logic_error"))

    def test_empty_string_returns_true(self):
        self.assertTrue(check_failure_class_coverage(""))

    def test_integration_warning_on_task(self):
        from molt.planner import check_failure_class_coverage
        task = {"failure_class": "(未分类)", "warning": ""}
        if not check_failure_class_coverage(str(task.get("failure_class", ""))):
            task["warning"] = str(task.get("warning", "")) + "unclear_failure_class"
        self.assertIn("unclear_failure_class", task["warning"])


if __name__ == "__main__":
    unittest.main()