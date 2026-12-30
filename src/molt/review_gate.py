"""Review gate: pre-flight checks that reject tasks with insufficient coverage or no expected gain."""

from __future__ import annotations

from typing import Any

COVERAGE_THRESHOLD = 0.8


def check_task(task: dict[str, Any]) -> tuple[bool, str]:
    """Return (passed, reason). Rejects tasks with low acceptance coverage or non-positive gain."""
    coverage = task.get("acceptance_coverage")
    if coverage is not None:
        try:
            cov_val = float(coverage)
        except (TypeError, ValueError):
            return False, f"invalid acceptance_coverage: {coverage!r}"
        if cov_val < COVERAGE_THRESHOLD:
            return False, f"acceptance_coverage {cov_val:.2f} < threshold {COVERAGE_THRESHOLD}"
    gain = task.get("expected_gain")
    if gain is not None:
        try:
            gain_val = float(gain)
        except (TypeError, ValueError):
            return False, f"invalid expected_gain: {gain!r}"
        if gain_val <= 0:
            return False, f"expected_gain {gain_val} <= 0"
    return True, "ok"
