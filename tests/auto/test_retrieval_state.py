import unittest

from molt.retrieval_state import RetrievalState


class TestRetrievalState(unittest.TestCase):
    def test_first_add_is_recorded(self):
        state = RetrievalState()
        result = state.add("src/molt/scout.py", "run_cycle")
        self.assertFalse(result["duplicate"])
        self.assertIn(("src/molt/scout.py", "run_cycle"), state.explored)

    def test_duplicate_add_removes_from_explored(self):
        state = RetrievalState()
        state.add("src/molt/scout.py", "run_cycle")
        result = state.add("src/molt/scout.py", "run_cycle")
        self.assertTrue(result["duplicate"])
        self.assertNotIn(("src/molt/scout.py", "run_cycle"), state.explored)

    def test_different_symbols_are_distinct(self):
        state = RetrievalState()
        first = state.add("src/molt/scout.py", "run_cycle")
        second = state.add("src/molt/scout.py", "scout_forever")
        self.assertFalse(first["duplicate"])
        self.assertFalse(second["duplicate"])
        self.assertEqual(len(state.explored), 2)

    def test_cannot_stop_before_verified(self):
        state = RetrievalState()
        state.add("src/molt/scout.py", "run_cycle")
        self.assertFalse(state.can_stop())

    def test_can_stop_after_verified(self):
        state = RetrievalState()
        self.assertFalse(state.can_stop())
        state.mark_verified("src/molt/scout.py", "run_cycle")
        self.assertTrue(state.can_stop())


if __name__ == "__main__":
    unittest.main()
