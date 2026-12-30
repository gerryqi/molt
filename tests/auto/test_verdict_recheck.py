import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from molt import world  # noqa: E402


class VerdictRecheckTest(unittest.TestCase):
    def test_recheck_failure_marks_failed_and_no_merge(self):
        calls = []

        def fake_run(name):
            calls.append(name)
            return False, "FAIL: assertion failed for " + name

        verdict = {
            "passed": True,
            "output": "ran tests/auto/test_sample_thing.py -> ok",
            "evidence": [],
        }
        result = world.accept_verdict(verdict, run_test=fake_run)
        self.assertFalse(result["merged"])
        self.assertFalse(result["verdict"]["passed"])
        self.assertTrue(result["verdict"].get("recheck_failed"))
        self.assertTrue(
            any("test_sample_thing.py" in e for e in result["verdict"]["evidence"])
        )
        self.assertTrue(calls)

    def test_recheck_success_keeps_passed_and_records(self):
        def fake_run(name):
            return True, "OK"

        verdict = {
            "passed": True,
            "output": "tests/auto/test_sample_thing.py",
            "evidence": [],
        }
        result = world.accept_verdict(verdict, run_test=fake_run)
        self.assertTrue(result["merged"])
        self.assertTrue(result["verdict"]["passed"])
        recheck = result["verdict"]["recheck"]
        self.assertTrue(recheck["rechecked"])
        self.assertIn("tests/auto/test_sample_thing.py", recheck["tests"])
        self.assertEqual(recheck["results"][0]["ok"], True)
        self.assertEqual(recheck["results"][0]["test"], "tests/auto/test_sample_thing.py")

    def test_extract_test_candidates(self):
        cands = world.extract_test_candidates(
            "see tests/auto/test_a.py and tests/auto/test_b.py", []
        )
        self.assertIn("tests/auto/test_a.py", cands)
        self.assertIn("tests/auto/test_b.py", cands)
        cands2 = world.extract_test_candidates(
            "", ["src/molt/world.py", "tests/auto/test_c.py"]
        )
        self.assertEqual(cands2, ["tests/auto/test_c.py"])


if __name__ == "__main__":
    unittest.main()
