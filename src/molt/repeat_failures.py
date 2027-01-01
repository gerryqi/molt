"""Repeated-failure dispatch hints (F-022).

Every rejected/failed task already carries a ``failure_class`` in the Ledger and Steward writes one
knowledge row per rejection.  What was missing is a *deterministic* read of that history at dispatch
time: when the same class repeats inside a short window, the next task brief gets a fixed
countermeasure line so the Artisan starts from the lesson instead of rediscovering it.

Hints are static text keyed by failure class.  They can only inform the brief; they never relax or
block a gate, so a repeated failure can never stall the loop by itself.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

REPEAT_THRESHOLD = 2
WINDOW_DAYS = 7

HINTS: dict[str, str] = {
    "tests_failed": (
        "提交前必须先跑通 `python scripts/tasks.py test`，只针对第一条 FAIL/ERROR 修根因，不要改测试期望来绕过。"
    ),
    "model_truncated": "候选 JSON 太长被截断：先缩小改动面（≤2 文件、≤150 行），只保留一个改动点和一个新增测试。",
    "rules_rejected": (
        "改动被沙箱路径/规模规则拒绝：只改 src/molt 下白名单文件，新增文件仅限 src/molt/*.py 与 tests/auto/test_*.py，"
        "单次 ≤3 文件 / ≤200 行。"
    ),
    "review_rejected": "验收被拒：逐条对照验收标准写证据，新增测试必须真的覆盖本次行为（在基线提交应失败）。",
    "budget_exhausted": "LLM 预算耗尽：等预算恢复后重试，不要反复提交空改动。",
    "deploy_failed": "部署后健康检查/回归失败：先在本地跑全量 unittest，并确认没有删除既有断言。",
}


def _cutoff(now: datetime | float | None, days: int) -> str:
    if now is None:
        moment = datetime.now(timezone.utc)
    elif isinstance(now, (int, float)):
        moment = datetime.fromtimestamp(float(now), tz=timezone.utc)
    elif now.tzinfo is None:
        moment = now.replace(tzinfo=timezone.utc)
    else:
        moment = now.astimezone(timezone.utc)
    return (moment - timedelta(days=int(days))).isoformat(timespec="seconds")


def repeated_classes(
    led: Any, *, now: datetime | float | None = None, days: int = WINDOW_DAYS, threshold: int = REPEAT_THRESHOLD
) -> list[dict[str, Any]]:
    """Failure classes with at least ``threshold`` failed/rejected tasks inside the window."""
    from . import workspace as _workspace

    try:
        rows = led.rows(
            "SELECT failure_class, COUNT(*) AS n, MAX(updated_at) AS last FROM tasks"
            " WHERE workspace_id = ? AND status IN ('failed', 'rejected')"
            " AND failure_class != '' AND updated_at >= ?"
            " GROUP BY failure_class HAVING n >= ? ORDER BY n DESC, last DESC",
            (_workspace.current_id(), _cutoff(now, days), int(threshold)),
        )
    except Exception:
        return []
    return [
        {"failure_class": str(row["failure_class"]), "count": int(row["n"]), "last": str(row["last"] or "")}
        for row in rows
    ]


def hint_lines(
    led: Any, *, now: datetime | float | None = None, days: int = WINDOW_DAYS, threshold: int = REPEAT_THRESHOLD
) -> list[str]:
    """One hint line per repeated class that has a static countermeasure."""
    lines: list[str] = []
    for item in repeated_classes(led, now=now, days=days, threshold=threshold):
        hint = HINTS.get(item["failure_class"])
        if hint:
            lines.append(f"- {item['failure_class']} ×{item['count']}: {hint}")
    return lines


def hint_block(
    led: Any, *, now: datetime | float | None = None, days: int = WINDOW_DAYS, threshold: int = REPEAT_THRESHOLD
) -> str:
    """Dispatch-time hint block ('' when no repeated failure class has a countermeasure)."""
    lines = hint_lines(led, now=now, days=days, threshold=threshold)
    if not lines:
        return ""
    return "重复失败提示（同一类失败近期重复出现，动工前先读）:\n" + "\n".join(lines)
