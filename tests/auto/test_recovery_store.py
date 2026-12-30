import unittest

from molt.recovery_store import RecoveryStore


def _case(task_id="t1", step="build", error="boom", retry="rerun", result="failed", utility=0):
    return {
        "task_id": task_id,
        "failed_step": step,
        "error": error,
        "retry_action": retry,
        "result": result,
        "utility": utility,
    }


class RecoveryStoreTest(unittest.TestCase):
    def test_write_then_retrieve_by_task(self):
        store = RecoveryStore(capacity=10)
        written = store.write(_case(task_id="task-42", step="tests"))
        self.assertEqual(written["task_id"], "task-42")
        got = store.find_by_task("task-42")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["failed_step"], "tests")
        self.assertEqual(got[0]["error"], "boom")
        self.assertEqual(got[0]["retry_action"], "rerun")
        self.assertEqual(got[0]["result"], "failed")

    def test_retrieve_same_kind_by_failed_step(self):
        store = RecoveryStore(capacity=10)
        store.write(_case(task_id="a", step="lint"))
        store.write(_case(task_id="b", step="lint"))
        store.write(_case(task_id="c", step="deploy"))
        same_kind = store.find_by_step("lint")
        self.assertEqual({c["task_id"] for c in same_kind}, {"a", "b"})

    def test_dedup_same_task_and_step_updates(self):
        store = RecoveryStore(capacity=10)
        store.write(_case(task_id="t", step="s", error="first", result="failed"))
        store.write(_case(task_id="t", step="s", error="second", result="fixed"))
        self.assertEqual(len(store), 1)
        got = store.find("t", "s")
        self.assertEqual(got["error"], "second")
        self.assertEqual(got["result"], "fixed")

    def test_capacity_evicts_lowest_utility_then_oldest(self):
        store = RecoveryStore(capacity=3)
        store.write(_case(task_id="t1", step="s1", utility=5))
        store.write(_case(task_id="t2", step="s2", utility=1))
        store.write(_case(task_id="t3", step="s3", utility=5))
        store.write(_case(task_id="t4", step="s4", utility=9))
        self.assertEqual(len(store), 3)
        remaining = {c["task_id"] for c in store}
        self.assertNotIn("t2", remaining)
        self.assertIn("t4", remaining)

        old = RecoveryStore(capacity=2)
        old.write(_case(task_id="x", step="s", utility=3))
        old.write(_case(task_id="y", step="s", utility=3))
        old.write(_case(task_id="z", step="s", utility=3))
        self.assertEqual({c["task_id"] for c in old}, {"y", "z"})


if __name__ == "__main__":
    unittest.main()
