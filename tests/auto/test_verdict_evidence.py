"""Auto tests for REQ-20261224-0230-3: verdict evidence verbatim check."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from molt.__main__ import main
from molt.verdict_evidence import check_verdict_evidence

ARTIFACTS = {
    "pytest": "tests passed: 3 failed: 0\nno warnings\n",
    "log": "build ok\nartifact written to dist/pkg.whl\n",
}

VERDICT = {
    "items": [
        {"id": "E1", "artifact": "pytest", "quote": "tests passed: 3"},
        {"id": "E2", "artifact": "log", "quote": "artifact written to dist/pkg.whl"},
    ]
}


def _run_cli(argv, out):
    with mock.patch.object(sys, "argv", argv), mock.patch(
        "molt.__main__.Settings.load", return_value=object()
    ), redirect_stdout(out):
        main()


class VerdictEvidenceFunctionTests(unittest.TestCase):
    def test_all_quotes_verbatim_returns_empty(self):
        self.assertEqual(check_verdict_evidence(VERDICT, ARTIFACTS), [])

    def test_altered_quote_returns_only_that_id(self):
        verdict = {
            "items": [
                {"id": "E1", "artifact": "pytest", "quote": "tests passed: 3"},
                {"id": "E2", "artifact": "log", "quote": "artifact written to dist/pkg-2.whl"},
            ]
        }
        self.assertEqual(check_verdict_evidence(verdict, ARTIFACTS), ["E2"])

    def test_missing_artifact_text_flags_item(self):
        verdict = {"items": [{"id": "E9", "artifact": "unknown", "quote": "anything"}]}
        self.assertEqual(check_verdict_evidence(verdict, ARTIFACTS), ["E9"])


class EvidenceNormalizationTests(unittest.TestCase):
    """Windows artifacts use CRLF; models quote LF. Comparisons must tolerate line endings/whitespace."""

    def test_crlf_artifact_with_lf_multiline_quote_passes(self):
        artifacts = {"tests.log": "line1\r\nRan 87 tests in 9.5s\r\n\r\nOK (skipped=3)\r\n"}
        verdict = {
            "items": [
                {"id": "E1", "artifact": "tests.log", "quote": "Ran 87 tests in 9.5s\n\nOK (skipped=3)"},
            ]
        }
        self.assertEqual(check_verdict_evidence(verdict, artifacts), [])

    def test_whitespace_rewrap_fallback(self):
        artifacts = {"diff.patch": "+def scan_text(text):\n+    return {\n+        \"suspicious\": False,\n+    }\n"}
        verdict = {
            "items": [
                {"id": "E2", "artifact": "diff.patch", "quote": "def scan_text(text):\nreturn { \"suspicious\": False, }"},
            ]
        }
        self.assertEqual(check_verdict_evidence(verdict, artifacts), [])

    def test_artifact_alias_resolves_short_names(self):
        artifacts = {"tests.log": "OK\n", "diff.patch": "+x = 1\n"}
        verdict = {
            "items": [
                {"id": "E1", "artifact": "tests", "quote": "OK"},
                {"id": "E2", "artifact": "diff", "quote": "+x = 1"},
            ]
        }
        self.assertEqual(check_verdict_evidence(verdict, artifacts), [])

    def test_invented_text_still_rejected_with_crlf_artifact(self):
        artifacts = {"tests.log": "Ran 3 tests\r\nOK\r\n"}
        verdict = {"items": [{"id": "E5", "artifact": "tests.log", "quote": "Ran 99 tests"}]}
        self.assertEqual(check_verdict_evidence(verdict, artifacts), ["E5"])


class GuardVerdictCliTests(unittest.TestCase):
    def _write(self, tmp: Path, name: str, data):
        path = tmp / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_cli_exits_zero_when_all_quotes_verbatim(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            vpath = self._write(tmp, "verdict.json", VERDICT)
            apath = self._write(tmp, "artifacts.json", ARTIFACTS)
            out = io.StringIO()
            with self.assertRaises(SystemExit) as cm:
                _run_cli(["molt", "guard-verdict", "--verdict", vpath, "--artifacts", apath], out)
            self.assertEqual(cm.exception.code, 0)

    def test_cli_exits_nonzero_when_quote_altered(self):
        verdict = {
            "items": [
                {"id": "E1", "artifact": "pytest", "quote": "tests passed: 3"},
                {"id": "E2", "artifact": "log", "quote": "something not in the log"},
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            vpath = self._write(tmp, "verdict.json", verdict)
            apath = self._write(tmp, "artifacts.json", ARTIFACTS)
            out = io.StringIO()
            with self.assertRaises(SystemExit) as cm:
                _run_cli(["molt", "guard-verdict", "--verdict", vpath, "--artifacts", apath], out)
            self.assertNotEqual(cm.exception.code, 0)
            self.assertIn("E2", out.getvalue())
            self.assertNotIn("E1", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class RepairQuotesTest(unittest.TestCase):
    def test_paraphrase_is_rewritten_to_verbatim_line(self):
        from molt.verdict_evidence import repair_quotes

        artifacts = {
            "diff.patch": "+def evaluate_deploy_threshold(delta, threshold=0):\n+    if delta < threshold:\n+        return 'deploy_reject'\n",
            "tests.log": "passed: 3",
        }
        verdict = {
            "satisfied": True,
            "items": [
                {
                    "id": "E5",
                    "artifact": "diff.patch",
                    "quote": "world.py 中 evaluate_deploy_threshold 计算差值并与可配置阈值比较，低于阈值时拒绝部署 deploy_reject",
                }
            ],
        }
        self.assertEqual(check_verdict_evidence(verdict, artifacts), ["E5"])
        repaired = repair_quotes(verdict, artifacts)
        self.assertEqual(repaired, ["E5"])
        self.assertIn("evaluate_deploy_threshold", verdict["items"][0]["quote"])
        self.assertEqual(check_verdict_evidence(verdict, artifacts), [])

    def test_no_matching_identifiers_leaves_item_alone(self):
        from molt.verdict_evidence import repair_quotes

        artifacts = {"diff.patch": "+print('hello')"}
        verdict = {"satisfied": True, "items": [{"id": "E1", "artifact": "diff.patch", "quote": "完全无关的一段描述文字"}]}
        self.assertEqual(repair_quotes(verdict, artifacts), [])
        self.assertEqual(check_verdict_evidence(verdict, artifacts), ["E1"])
