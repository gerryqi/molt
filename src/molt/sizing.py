"""Size gate: deterministic rules that keep every requirement a small single-step change.

A requirement that exceeds the budget is not dispatched to Artisan: Steward first splits it into
smaller step requirements (see steward.split_requirement). The same numbers are shared with the
Scout prompt, the requirement card template and the Steward brief prompt.
"""

from __future__ import annotations

from typing import Any

MAX_CHANGE_POINTS = 2
MAX_ACCEPTANCE = 2
MAX_FILES = 2
MAX_LINES = 150

SIZE_RED_LINE = (
    "规模红线：单步可完成——最多 2 个改动点 / ≤150 行改动 / 只新增 1 个 tests/auto/test_*.py"
    "（Web 任务：1 个 web/src/components/*.test.tsx + 两个 i18n 字典）；超过就先拆小"
)
SPLIT_SOURCE_PREFIX = "split:"


def size_report(req: dict[str, Any]) -> dict[str, Any]:
    change_points = req.get("change_points") or []
    acceptance = req.get("acceptance") or []
    reasons: list[str] = []
    if len(change_points) > MAX_CHANGE_POINTS:
        reasons.append(f"改动点 {len(change_points)} > {MAX_CHANGE_POINTS}")
    if len(acceptance) > MAX_ACCEPTANCE:
        reasons.append(f"验收标准 {len(acceptance)} > {MAX_ACCEPTANCE}")
    return {
        "change_points": len(change_points),
        "acceptance": len(acceptance),
        "big": bool(reasons),
        "reasons": reasons,
    }


def needs_split(req: dict[str, Any]) -> bool:
    """True when the requirement is too large to build in one small step (children are never re-split)."""
    if str(req.get("source", "")).startswith(SPLIT_SOURCE_PREFIX):
        return False
    return bool(size_report(req)["big"])
