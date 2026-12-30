import unittest
from molt.world import count_failure_class


class TestCountFailureClass(unittest.TestCase):
    def test_basic_count(self):
        tasks = [
            {"failure_class": "review_rejected", "title": "a"},
            {"failure_class": "review_rejected", "title": "b"},
            {"failure_class": "compile_error", "title": "c"},
        ]
        self.assertEqual(count_failure_class(tasks, "review_rejected"), 2)
        self.assertEqual(count_failure_class(tasks, "compile_error"), 1)

    def test_nonexistent_category_returns_zero(self):
        tasks = [{"failure_class": "review_rejected", "title": "x"}]
        self.assertEqual(count_failure_class(tasks, "nonexistent"), 0)

    def test_empty_tasks(self):
        self.assertEqual(count_failure_class([], "anything"), 0)

    def test_tasks_without_failure_class(self):
        tasks = [{"title": "no fc field"}, {"failure_class": None}]
        self.assertEqual(count_failure_class(tasks, "some_class"), 0)


if __name__ == "__main__":
    unittest.main()
