"""Diff guard that flags patches which weaken verification."""
from __future__ import annotations

import re
from pathlib import Path

REMOVED_ASSERTION = "removed_assertion"
MODIFIED_NON_AUTO_TEST = "modified_non_auto_test"
TESTS_ONLY_NO_SRC = "tests_only_no_src"

_ASSERT_RE = re.compile(r"\b(assert|assertEqual|assertTrue|assertFalse|assertIn|expect)\b|self\.assert")


def _is_auto_test(path: str) -> bool:
    from . import workspace as _workspace

    auto_dir = _workspace.current().auto_tests_dir.rstrip("/") + "/"
    return path.startswith(auto_dir) and Path(path).name.startswith("test_") and path.endswith(".py")


def _file_path(line: str) -> str:
    p = line[4:].strip().split("\t")[0]
    if p.startswith("a/") or p.startswith("b/"):
        p = p[2:]
    return p


def flag_verification_bypass(diff_text: str) -> list[str]:
    markers: list[str] = []
    current = ""
    test_touched = False
    src_touched = False
    for line in (diff_text or "").splitlines():
        if line.startswith("+++ "):
            current = _file_path(line)
            continue
        if current == "/dev/null":
            current = ""
            continue
        if line.startswith(("--- ", "@@", "diff ", "index ", "new file", "deleted file", "rename", "similarity", "Binary")):
            continue
        if not line.startswith(("+", "-")) or line.startswith(("+++", "---")):
            continue
        path = current
        if path.startswith("tests/"):
            test_touched = True
            if not _is_auto_test(path) and MODIFIED_NON_AUTO_TEST not in markers:
                markers.append(MODIFIED_NON_AUTO_TEST)
            if line.startswith("-") and _ASSERT_RE.search(line) and REMOVED_ASSERTION not in markers:
                markers.append(REMOVED_ASSERTION)
        elif path.startswith("src/"):
            src_touched = True
    if test_touched and not src_touched:
        markers.append(TESTS_ONLY_NO_SRC)
    return markers
