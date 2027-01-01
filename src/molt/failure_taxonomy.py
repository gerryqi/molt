"""Deterministic failure attribution (B-04).

Maps free-form task/rejection/deploy reasons to one of six fixed classes so the
replay report and the Ledger can aggregate failure distributions without an LLM.
"""

from __future__ import annotations

FAILURE_CLASSES = (
    "tests_failed",
    "model_truncated",
    "rules_rejected",
    "gate_rejected",
    "review_rejected",
    "budget_exhausted",
    "deploy_failed",
)

_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "budget_exhausted",
        ("budget exhausted", "budget_exhausted", "llm budget", "预算耗尽", "预算"),
    ),
    (
        "model_truncated",
        (
            "model output is not valid json",
            "invalid json",
            "output truncated",
            "empty content",
            "finish_reason",
            "llmerror",
            "model call failed",
            "review unavailable",
        ),
    ),
    (
        "rules_rejected",
        (
            "forbidden reference",
            "path is frozen",
            "path is not editable",
            "new file path not allowed",
            "change too large",
            "too many files",
            "invalid path",
            "candidate produced no",
            "rules rejected",
            "find text not found",
            "matched",
            "new file already exists",
            "edit missing",
            "payload must have",
            "candidate payload",
            "ruleerror",
            "not allowed",
        ),
    ),
    (
        "deploy_failed",
        (
            "deploy failed",
            "deploy_failed",
            "deploy regression",
            "deploy_regression",
            "missing snapshot",
            "health check",
            "rollback",
        ),
    ),
    (
        "tests_failed",
        (
            "tests failed",
            "checks failed",
            "self-test failed",
            "test failed",
            "tests_auto",
            "assertionerror",
            "worktree missing",
        ),
    ),
    (
        "gate_rejected",
        (
            "证明门拒绝",
            "web 门拒绝",
            "第二意见拒绝",
            "反作弊 diff 守卫",
            "验收标准要求新增的文件未出现在 diff 中",
            "proof gate",
            "web gate",
            "second opinion",
            "guard marker",
            "acceptance precheck",
        ),
    ),
    (
        "review_rejected",
        (
            "not satisfied",
            "unsatisfied",
            "requirements not satisfied",
            "不满足",
            "证据引文",
            "抽查重跑",
            "回归守卫",
            "recheck",
            "regression",
            "review",
            "rejected",
            "验收",
            "verdict",
        ),
    ),
)


def classify(reason: str) -> str:
    """Return the deterministic failure class for a free-form reason string."""
    text = str(reason or "").lower()
    for name, needles in _RULES:
        if any(needle in text for needle in needles):
            return name
    return "review_rejected"


def classify_task(
    reason: str = "",
    *,
    tests_ok: bool | None = None,
    guard_markers: list[str] | None = None,
    recheck_failed: bool = False,
    regression_failed: list[str] | None = None,
    gate_failed: bool = False,
) -> str:
    """Map structured review/task signals to one of FAILURE_CLASSES deterministically.

    Priority: budget_exhausted > model_truncated > rules_rejected > deploy_failed >
    tests_failed (failed machine checks) > gate_rejected (deterministic gates: diff guard,
    proof gate, web gate, second opinion, acceptance precheck) >
    review_rejected (evidence/recheck/regression/LLM verdict).
    """
    text = str(reason or "").lower()
    if any(key in text for key in ("budget exhausted", "budget_exhausted", "llm budget", "预算")):
        return "budget_exhausted"
    if any(
        key in text
        for key in (
            "model output is not valid json",
            "invalid json",
            "output truncated",
            "empty content",
            "finish_reason",
            "llmerror",
            "model call failed",
            "review unavailable",
        )
    ):
        return "model_truncated"
    if any(
        key in text
        for key in (
            "forbidden reference",
            "path is frozen",
            "path is not editable",
            "new file path not allowed",
            "change too large",
            "too many files",
            "invalid path",
            "candidate produced no",
            "rules rejected",
            "ruleerror",
        )
    ):
        return "rules_rejected"
    if any(
        key in text
        for key in (
            "deploy failed",
            "deploy_failed",
            "deploy regression",
            "deploy_regression",
            "missing snapshot",
        )
    ):
        return "deploy_failed"
    if tests_ok is False or any(
        key in text for key in ("tests failed", "checks failed", "self-test failed", "test failed")
    ):
        return "tests_failed"
    if gate_failed or guard_markers:
        return "gate_rejected"
    if recheck_failed or regression_failed:
        return "review_rejected"
    return classify(reason)


def is_failure_class(value: str) -> bool:
    return str(value or "") in FAILURE_CLASSES
