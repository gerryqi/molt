"""Pre-deploy release verification against known failure patterns."""

from __future__ import annotations

from typing import Any


def _match_pattern(pattern: dict[str, Any], context: dict[str, Any]) -> str | None:
    """Return a reason string if pattern matches context, else None."""
    conditions = pattern.get("match_conditions", {})
    if not conditions:
        # Fallback: match by pattern_name appearing in context keys/values
        name = pattern.get("pattern_name", "")
        if name and name in str(context):
            return f"context matches known pattern '{name}'"
        return None
    for key, expected in conditions.items():
        actual = context.get(key)
        if actual is None:
            continue
        # Support list membership and exact equality
        if isinstance(expected, list):
            if actual not in expected:
                return None
        else:
            if actual != expected:
                return None
    return f"pattern '{pattern.get('pattern_name', 'unknown')}' conditions met"


def verify_release(patterns: list[dict[str, Any]], context: dict[str, Any]) -> tuple[bool, list[str]]:
    """Check context against known failure patterns.

    Returns (True, []) if no pattern matches, (False, [reasons]) otherwise.
    """
    reasons: list[str] = []
    for pattern in patterns:
        reason = _match_pattern(pattern, context)
        if reason is not None:
            reasons.append(reason)
    if reasons:
        return False, reasons
    return True, []
