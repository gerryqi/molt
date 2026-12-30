"""Failure-mode rule engine for upstream gate checks."""

from __future__ import annotations

from typing import Any


def _missing_test_file(task: dict[str, Any]) -> bool:
    """Detect tasks that change source but lack a corresponding test."""
    files = task.get("files", [])
    if not files:
        return False
    has_src = any(
        isinstance(f, str) and f.startswith("src/") and f.endswith(".py")
        for f in files
    )
    has_test = any(
        isinstance(f, str) and f.startswith("tests/")
        for f in files
    )
    return has_src and not has_test


FAILURE_RULES: list[dict[str, Any]] = [
    {
        "name": "missing_test_file",
        "pattern": "任务缺少对应测试文件",
        "check": _missing_test_file,
    },
]


def check_plan(task: dict[str, Any]) -> bool:
    """Return True if the task matches a known failure pattern."""
    for rule in FAILURE_RULES:
        try:
            if rule["check"](task):
                return True
        except (TypeError, KeyError):
            continue
    return False
