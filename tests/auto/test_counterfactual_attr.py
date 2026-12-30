import tempfile
import unittest
from pathlib import Path

from molt import scout


class FakeLedger:
    def __init__(self):
        self.events = []

    def audit(self, actor, kind, subject, payload=None):
        self.events.append(
            {"actor": actor, "kind": kind, "subject": subject, "payload": payload or {}}
        )


def _write(directory, name, content):
    path = Path(directory) / name
    path.write_text(content, encoding="utf-8")
    return path


class TestCounterfactualAttribution(unittest.TestCase):
    def test_both_fail_is_preexisting(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = Path(tmp) / "prev"
            cand = Path(tmp) / "cand"
            prev.mkdir()
            cand.mkdir()
            fail = "import sys\nsys.exit(1)\n"
            _write(prev, "run.py", fail)
            _write(cand, "run.py", fail)
            led = FakeLedger()
            result = scout.attribute_failure(
                str(prev),
                str(cand),
                "run.py",
                ledger=led,
                candidate_tag="v-cand",
                prev_tag="v-prev",
            )
            self.assertEqual(result["cause"], "preexisting")
            self.assertTrue(result["ok"])
            payload = led.events[-1]["payload"]
            self.assertEqual(payload["cause"], "preexisting")
            self.assertEqual(payload["candidate_tag"], "v-cand")
            self.assertEqual(payload["prev_tag"], "v-prev")

    def test_only_cand_fail_is_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = Path(tmp) / "prev"
            cand = Path(tmp) / "cand"
            prev.mkdir()
            cand.mkdir()
            _write(prev, "run.py", "print('ok')\n")
            _write(cand, "run.py", "import sys\nsys.exit(1)\n")
            led = FakeLedger()
            result = scout.attribute_failure(
                str(prev),
                str(cand),
                "run.py",
                ledger=led,
                candidate_tag="v-cand",
                prev_tag="v-prev",
            )
            self.assertEqual(result["cause"], "regression")
            self.assertTrue(result["ok"])
            payload = led.events[-1]["payload"]
            self.assertEqual(payload["cause"], "regression")

    def test_missing_prev_dir_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            cand = Path(tmp) / "cand"
            cand.mkdir()
            _write(cand, "run.py", "import sys\nsys.exit(1)\n")
            led = FakeLedger()
            result = scout.attribute_failure(
                str(Path(tmp) / "nope"),
                str(cand),
                "run.py",
                ledger=led,
                candidate_tag="v-cand",
                prev_tag="v-prev",
            )
            self.assertEqual(result["cause"], "unknown")
            self.assertTrue(result["ok"])
            payload = led.events[-1]["payload"]
            self.assertEqual(payload["cause"], "unknown")
            self.assertEqual(payload["candidate_tag"], "v-cand")
            self.assertEqual(payload["prev_tag"], "v-prev")

    def test_missing_command_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = Path(tmp) / "prev"
            cand = Path(tmp) / "cand"
            prev.mkdir()
            cand.mkdir()
            led = FakeLedger()
            result = scout.attribute_failure(
                str(prev),
                str(cand),
                "run.py",
                ledger=led,
                candidate_tag="v-cand",
                prev_tag="v-prev",
            )
            self.assertEqual(result["cause"], "unknown")
            self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()
