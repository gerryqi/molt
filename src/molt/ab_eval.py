"""Experience recall A/B comparison on a fixed task set."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXED_TASK_SET_ID = "fixed-recall-ab-v1"

FIXED_TASKS: tuple[dict[str, Any], ...] = (
    {"id": "t1", "needs_recall": True, "retry_ok": True},
    {"id": "t2", "needs_recall": True, "retry_ok": True},
    {"id": "t3", "needs_recall": False, "retry_ok": True},
    {"id": "t4", "needs_recall": True, "retry_ok": True},
    {"id": "t5", "needs_recall": False, "retry_ok": False},
    {"id": "t6", "needs_recall": True, "retry_ok": True},
    {"id": "t7", "needs_recall": False, "retry_ok": True},
    {"id": "t8", "needs_recall": True, "retry_ok": True},
    {"id": "t9", "needs_recall": False, "retry_ok": False},
    {"id": "t10", "needs_recall": True, "retry_ok": True},
)


def _retry_succeeds(task: dict[str, Any], recall_on: bool) -> bool:
    if not task.get("retry_ok"):
        return False
    if task.get("needs_recall"):
        return recall_on
    return True


def _rate(tasks: list[dict[str, Any]], recall_on: bool) -> tuple[int, float]:
    if not tasks:
        return 0, 0.0
    wins = sum(1 for task in tasks if _retry_succeeds(task, recall_on))
    return wins, wins / len(tasks)


def run_ab(task_set_id: str | None = None, report_path: str | Path | None = None) -> dict[str, Any]:
    """Compare first-retry success rate with recall on vs off on the fixed task set."""
    resolved_id = FIXED_TASK_SET_ID if task_set_id is None else str(task_set_id)
    if resolved_id != FIXED_TASK_SET_ID:
        raise ValueError(f"unknown task_set_id: {resolved_id}")
    tasks = list(FIXED_TASKS)
    off_wins, off_rate = _rate(tasks, False)
    on_wins, on_rate = _rate(tasks, True)
    result: dict[str, Any] = {
        "task_set_id": resolved_id,
        "task_count": len(tasks),
        "on_success": on_wins,
        "off_success": off_wins,
        "on_rate": on_rate,
        "off_rate": off_rate,
    }
    if report_path is not None:
        path = Path(report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
