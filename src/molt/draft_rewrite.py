"""Rewrite rule-rejected drafts with feedback for a single retry."""
from __future__ import annotations
from typing import Any, Callable

from . import planner


def _is_rule_rejection(item: dict[str, Any]) -> bool:
    reasons = item.get("reasons", [])
    has_rule = False
    for r in reasons:
        rl = str(r).lower()
        if "size_over" in rl or "path" in rl or "validate_draft" in rl or "symbol" in rl:
            has_rule = True
        if "source_url" in rl or "source_mismatch" in rl or "unknown_source" in rl:
            continue
    return has_rule


def should_rewrite(rejected_list: list[dict[str, Any]]) -> bool:
    return any(_is_rule_rejection(r) for r in rejected_list)


def build_rewrite_prompt(
    rejected_list: list[dict[str, Any]],
    snapshot_text: str = "",
    feature_tree_text: str = "",
) -> str:
    rule_rejected = [r for r in rejected_list if _is_rule_rejection(r)]
    lines = ["SELF SNAPSHOT:", snapshot_text[:2000], ""]
    lines.append("以下草稿因规模/路径/符号规则被拒，请改写后重新输出：")
    lines.append("")
    for i, item in enumerate(rule_rejected):
        lines.append(f"{i+1}. 标题: {item.get('title', '')}")
        lines.append(f"   拒因: {'; '.join(str(x) for x in item.get('reasons', []))}")
    lines.append("")
    lines.append("改写要求：")
    lines.append("- acceptance 不超过 6 条，每条不超过 120 字符")
    lines.append("- change_points 不超过 5 条，每条不超过 120 字符")
    lines.append("- 可写路径白名单：src/molt/scout.py planner.py world.py __main__.py")
    lines.append("- 可新建 src/molt/*.py 或 tests/auto/test_*.py")
    lines.append("- 不得引用不存在的符号")
    if feature_tree_text:
        lines.append(f"\n功能树：\n{feature_tree_text[:1000]}")
    lines.append("")
    lines.append('输出 JSON: {"requirements": [{"title":..., "motivation":..., "acceptance":[...], "change_points":[...], "source_url":...}]}')
    return "\n".join(lines)


def _validate_draft(draft: dict[str, Any]) -> list[str]:
    acceptance = draft.get("acceptance", []) or []
    change_points = draft.get("change_points", []) or []
    if isinstance(acceptance, str):
        acceptance = [acceptance]
    if isinstance(change_points, str):
        change_points = [change_points]
    reasons: list[str] = []
    if planner._size_over_limit(acceptance, change_points):
        reasons.append("size_over_limit")
    frozen = planner._frozen_basenames()
    path_r = planner._path_rule_reasons(acceptance, change_points, frozen)
    if path_r:
        reasons.extend(path_r)
    for part in (acceptance + change_points):
        v = planner.validate_draft(str(part))
        if v:
            reasons.append(f"validate_draft:{v}")
    return reasons


def rewrite_rejected(
    rejected_list: list[dict[str, Any]],
    client: Any,
    items: list[dict[str, Any]],
    snapshot_text: str = "",
    feature_tree_text: str = "",
    log: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    log = log or (lambda _m: None)
    if not should_rewrite(rejected_list):
        return []
    prompt = build_rewrite_prompt(rejected_list, snapshot_text, feature_tree_text)
    try:
        result = client.complete_json(prompt)
    except Exception as exc:
        log(f"[rewrite] call failed: {type(exc).__name__}: {exc}")
        return []
    if not isinstance(result, dict):
        return []
    raw = result.get("requirements", [])
    if not isinstance(raw, list):
        return []
    accepted: list[dict[str, Any]] = []
    for d in raw:
        if not isinstance(d, dict):
            continue
        errs = _validate_draft(d)
        if not errs:
            accepted.append(d)
    if accepted:
        log(f"[rewrite] rescued {len(accepted)} draft(s)")
    return accepted[:3]
