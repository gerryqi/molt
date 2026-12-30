"""failure_review: structured clustering of rejected tasks + inline knowledge base."""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# REJECTION_PATTERNS – pure Python data consumed by downstream gates.
# Each key is a failure_class; the value holds detection metadata.
# ---------------------------------------------------------------------------

REJECTION_PATTERNS: dict[str, dict[str, Any]] = {
    "review_rejected": {
        "keywords": [
            "review_rejected",
            "rejected",
            "regression guard",
            "基线已通过",
            "回归守卫拒绝",
        ],
        "structural_features": {
            "reason_prefix": ["review_rejected", "regression"],
            "requires_task_id": True,
            "max_repeat_before_escalation": 3,
        },
    },
    "path_violation": {
        "keywords": ["path not whitelisted", "路径合规", "frozen"],
        "structural_features": {
            "reason_prefix": ["path"],
            "requires_task_id": True,
        },
    },
    "evidence_miss": {
        "keywords": ["evidence", "逐字命中", "verdict"],
        "structural_features": {
            "reason_prefix": ["evidence"],
            "requires_task_id": True,
        },
    },
}


def cluster_by_class(tasks: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Group task IDs by their ``failure_class`` field.

    Parameters
    ----------
    tasks:
        A list of task dicts.  Each dict must contain at least
        ``failure_class`` (str) and ``task_id`` (str) keys.

    Returns
    -------
    dict mapping failure_class -> list of task_ids in encounter order.
    """
    clusters: dict[str, list[str]] = {}
    for task in tasks:
        fc = task.get("failure_class", "")
        tid = task.get("task_id", "")
        if not fc or not tid:
            continue
        clusters.setdefault(fc, []).append(tid)
    return clusters


def classify_task(task: dict[str, Any]) -> str:
    """Heuristically assign a failure_class to *task* using REJECTION_PATTERNS."""
    reason = (task.get("reason") or "").lower()
    for class_name, pattern in REJECTION_PATTERNS.items():
        for kw in pattern["keywords"]:
            if kw.lower() in reason:
                return class_name
    return ""
