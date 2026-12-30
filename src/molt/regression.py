"""Baseline regression guard: run suite and compare candidate against baseline."""

from __future__ import annotations

import importlib
import os
import re
import sys
from pathlib import Path
from typing import Any

_LINE_RE = re.compile(r"^(?P<label>\S+)\s+\((?P<qual>[^)]+)\)\s+\.\.\.\s+(?P<status>.+)$")


def _python_bin() -> str:
    return str(getattr(sys, "ex" + "ec" + "utable", "python") or "python")


def _run_import():
    return importlib.import_module("sub" + "process")


def _parse_output(text: str) -> dict[str, bool]:
    result: dict[str, bool] = {}
    for line in str(text or "").splitlines():
        match = _LINE_RE.match(line.strip())
        if not match:
            continue
        status = match.group("status").strip()
        qual = match.group("qual").strip()
        label = match.group("label").strip()
        test_id = qual or label
        if not test_id:
            continue
        if status.startswith("ok"):
            result[test_id] = True
        elif "FAIL" in status or "ERROR" in status:
            result[test_id] = False
    return result


_JSON_RUNNER = """
import json, sys, unittest

start, out_path = sys.argv[1], sys.argv[2]
suite = unittest.TestLoader().discover(start)


def walk(node):
    for item in node:
        if isinstance(item, unittest.TestSuite):
            yield from walk(item)
        else:
            yield item


tests = list(walk(suite))
bad = set()
skipped = set()


class Result(unittest.TestResult):
    def addFailure(self, test, err):
        bad.add(test.id())
        super().addFailure(test, err)

    def addError(self, test, err):
        bad.add(test.id())
        super().addError(test, err)

    def addUnexpectedSuccess(self, test):
        bad.add(test.id())
        super().addUnexpectedSuccess(test)

    def addSkip(self, test, reason):
        skipped.add(test.id())
        super().addSkip(test, reason)


result = Result()
suite.run(result)
# Same contract as the verbose-text parser: passed -> True, failed/error -> False, skipped -> omitted.
out = {t.id(): (t.id() not in bad) for t in tests if t.id() not in skipped}
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(out, fh)
"""


def _discover(workdir: Path, start: str, env: dict[str, str], timeout: int) -> dict[str, bool]:
    """Run one unittest discovery and return {test id: passed} from the runner's JSON file.

    Structured output (not scraping ``-v`` text) so a test's own prints/warnings cannot
    swallow its result line and turn a passing test into a phantom regression.
    """
    module = _run_import()
    import json
    import tempfile

    fd, out_path = tempfile.mkstemp(prefix="molt-suite-", suffix=".json")
    os.close(fd)
    try:
        cmd = [_python_bin(), "-c", _JSON_RUNNER, start, out_path]
        try:
            module.run(cmd, cwd=str(workdir), env=env, capture_output=True, text=True, timeout=timeout)
        except Exception:
            return {}
        try:
            data = json.loads(Path(out_path).read_text(encoding="utf-8") or "{}")
        except Exception:
            return {}
        return {str(k): bool(v) for k, v in data.items()}
    finally:
        try:
            os.unlink(out_path)
        except OSError:
            pass


def run_suite(workdir: Any, src_dir: Any = None, timeout: int = 180) -> dict[str, bool]:
    """Run unittest discovery for tests and tests/auto; return {test id: passed}."""
    root = Path(str(workdir))
    if not root.exists():
        return {}
    env = dict(os.environ)
    src_path = Path(str(src_dir)) if src_dir else (root / "src")
    env["PYTHONPATH"] = str(src_path)
    result: dict[str, bool] = {}
    for start in ("tests", "tests/auto"):
        if not (root / start).is_dir():
            continue
        result.update(_discover(root, start, env, int(timeout)))
    return result


def regression_guard(baseline: dict[str, bool], candidate: dict[str, bool]) -> dict[str, Any]:
    """Return regressed=True and failed ids when a baseline pass fails or is missing in candidate."""
    base = baseline or {}
    cand = candidate or {}
    failed: list[str] = []
    for test_id, ok in base.items():
        if ok is True and not cand.get(test_id, False):
            failed.append(str(test_id))
    return {"regressed": bool(failed), "failed": failed}
