import unittest

from molt.planner import check_retry_gate


class _Task:
    def __init__(self, rejection_history):
        self.rejection_history = rejection_history


class TestCheckRetryGate(unittest.TestCase):
    def test_same_reason_twice_returns_false(self):
        task = _Task([{"reason": "size_over_limit"}, {"reason": "size_over_limit"}])
        self.assertFalse(check_retry_gate(task))

    def test_single_reason_returns_true(self):
        task = _Task([{"reason": "size_over_limit"}])
        self.assertTrue(check_retry_gate(task))

    def test_empty_history_returns_true(self):
        task = _Task([])
        self.assertTrue(check_retry_gate(task))

    def test_different_reasons_each_once_returns_true(self):
        task = _Task([{"reason": "a"}, {"reason": "b"}])
        self.assertTrue(check_retry_gate(task))

    def test_dict_task_supported(self):
        task = {"rejection_history": [{"reason": "x"}, {"reason": "x"}]}
        self.assertFalse(check_retry_gate(task))


if __name__ == "__main__":
    unittest.main()
