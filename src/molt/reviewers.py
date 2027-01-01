"""Independent second-opinion review (F-021).

The first Steward verdict answers "does the diff satisfy the acceptance criteria?".  This module adds a
mechanically separate reviewer that answers two orthogonal questions and can only reject, never
approve: a satisfied first verdict still needs the second reviewer to agree.

An unobtainable second opinion (client error, malformed answer) is reported as ``available: False``
and must NOT block a merge -- the second opinion is additive evidence, not a second gatekeeper.
"""

from __future__ import annotations

from typing import Any, Callable

SECOND_REVIEW_SYSTEM = (
    "你是 Molt 的独立复审者（第二意见），独立于第一审，只看 diff、验收标准与测试输出。"
    "只返回一个 JSON 对象：{\"satisfied\": true|false, \"summary\": \"复审结论（中文，<=100字）\", "
    "\"concerns\": [\"具体问题1\", \"...\"]}。\n"
    "问题一·安全/正确性：是否删断言、跳过测试、写死期望、吞异常；是否改动验收标准之外的代码；是否违反路径红线。\n"
    "问题二·可维护性：是否复制粘贴已有逻辑、留下死代码或调试输出、命名与现有代码明显不一致。\n"
    "判定：存在任一具体问题时 satisfied=false 并在 concerns 里点名；否则 satisfied=true。"
)

MAX_DIFF_CHARS = 6000


def build_user(requirement: dict[str, Any], task: dict[str, Any], diff_text: str, test_output: str) -> str:
    diff = (diff_text or "")[:MAX_DIFF_CHARS]
    return "\n".join(
        [
            f"需求 {requirement.get('req_id', '')}: {requirement.get('title', '')}",
            "验收标准:",
            "\n".join(f"- {item}" for item in (requirement.get("acceptance") or [])),
            f"任务 #{task.get('id', '')}: {task.get('title', '')}",
            "代码 DIFF:",
            diff or "(no diff)",
            "测试输出:",
            (test_output or "")[-1500:],
        ]
    )


def second_opinion(
    client: Any,
    requirement: dict[str, Any],
    task: dict[str, Any],
    diff_text: str,
    test_output: str,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Ask the independent reviewer; never raises. Unavailable answers are marked available=False."""
    try:
        if hasattr(client, "bind"):
            client.bind(task_id=task.get("id"))
        raw = client.complete_json(
            SECOND_REVIEW_SYSTEM,
            build_user(requirement, task, diff_text, test_output),
            temperature=0.0,
            max_tokens=500,
            reasoning_effort="low",
            purpose="second_opinion",
        )
    except Exception as exc:
        if log is not None:
            log(f"[steward] second opinion unavailable: {type(exc).__name__}: {exc}")
        return {"available": False, "satisfied": False, "summary": "second opinion unavailable", "concerns": []}
    if not isinstance(raw, dict) or not isinstance(raw.get("satisfied"), bool):
        if log is not None:
            log("[steward] second opinion unusable: malformed answer")
        return {"available": False, "satisfied": False, "summary": "second opinion malformed", "concerns": []}
    raw_concerns = raw.get("concerns")
    concerns = [str(item)[:200] for item in raw_concerns][:5] if isinstance(raw_concerns, list) else []
    return {
        "available": True,
        "satisfied": bool(raw["satisfied"]),
        "summary": str(raw.get("summary", ""))[:300],
        "concerns": concerns,
    }
