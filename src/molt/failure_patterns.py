"""Known failure pattern signatures for planner front-door checks."""

from __future__ import annotations

from typing import Any, Callable


def _check_tests_failed(task: dict[str, Any]) -> bool:
    """Detect if a task failure is due to test failures."""
    fc = str(task.get("failure_class", "")).lower()
    if fc == "tests_failed":
        return True
    msg = str(task.get("message", "") or task.get("output", "")).lower()
    if "tests_failed" in msg or "test failure" in msg:
        return True
    return bool(task.get("tests_failed"))


def _check_path_violation(task: dict[str, Any]) -> bool:
    """Detect if a task failed due to path whitelist violation."""
    fc = str(task.get("failure_class", "")).lower()
    if fc == "path_violation":
        return True
    msg = str(task.get("message", "") or task.get("output", "")).lower()
    if "path not whitelisted" in msg or "path_violation" in msg:
        return True
    return bool(task.get("path_violation"))


def _check_gate_skip(task: dict[str, Any]) -> bool:
    """Detect if a task was blocked by a gate check."""
    fc = str(task.get("failure_class", "")).lower()
    if fc == "gate_skip":
        return True
    msg = str(task.get("message", "") or task.get("output", "")).lower()
    if "gate skip" in msg or "gate_skip" in msg:
        return True
    return bool(task.get("gate_skip"))


FAILURE_SIGNATURES: list[dict[str, Any]] = [
    {
        "failure_class": "tests_failed",
        "trigger_description": "Task execution resulted in one or more test failures.",
        "check_fn": _check_tests_failed,
    },
    {
        "failure_class": "path_violation",
        "trigger_description": "Task attempted to write to a non-whitelisted path.",
        "check_fn": _check_path_violation,
    },
    {
        "failure_class": "gate_skip",
        "trigger_description": "Task was blocked by a pre-execution gate check.",
        "check_fn": _check_gate_skip,
    },
]


def match_failure_class(task: dict[str, Any]) -> str | None:
    """Match a task against known failure signatures.

    Returns the failure_class string of the first matching signature,
    or None if no known pattern matches.
    """
    for sig in FAILURE_SIGNATURES:
        check_fn: Callable[[dict[str, Any]], bool] = sig["check_fn"]
        if check_fn(task):
            return sig["failure_class"]
    return None
