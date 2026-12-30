import json
import tempfile
import unittest
from pathlib import Path

from molt.world import should_deploy


class TestShouldDeploy(unittest.TestCase):

    def _make_baselines(self, tmp: Path, tag: str, pass_rate: float) -> None:
        d = tmp / "baselines"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{tag}.json").write_text(json.dumps({"pass_rate": pass_rate}), encoding="utf-8")

    def test_candidate_worse_than_active_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            self._make_baselines(tmp, "v-cand", 0.70)
            self._make_baselines(tmp, "v-active", 0.85)
            result = should_deploy("v-cand", "v-active", state_dir=tmp)
            self.assertFalse(result)
            events_file = tmp / "deploy_events.jsonl"
            self.assertTrue(events_file.exists())
            event = json.loads(events_file.read_text(encoding="utf-8").strip())
            self.assertEqual(event["event"], "deploy_held")

    def test_candidate_better_than_active_returns_true(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            self._make_baselines(tmp, "v-cand", 0.90)
            self._make_baselines(tmp, "v-active", 0.85)
            result = should_deploy("v-cand", "v-active", state_dir=tmp)
            self.assertTrue(result)

    def test_candidate_baseline_missing_returns_true(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Only create active baseline, candidate is missing
            d = tmp / "baselines"
            d.mkdir(parents=True, exist_ok=True)
            (d / "v-active.json").write_text(json.dumps({"pass_rate": 0.5}), encoding="utf-8")
            result = should_deploy("v-cand", "v-active", state_dir=tmp)
            self.assertTrue(result)

    def test_candidate_equal_to_active_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            self._make_baselines(tmp, "v-cand", 0.80)
            self._make_baselines(tmp, "v-active", 0.80)
            result = should_deploy("v-cand", "v-active", state_dir=tmp)
            self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
