"""Internal eval task prefixes and recursion exclusion (B-08).

Eval/benchmark loops must never feed their own tasks back into the evolution loop
(requirement generation -> tasks -> proposals -> more tasks). Internal requirements,
tasks and experience entries carry a reserved prefix and are skipped by Scout proposal
listening, the Steward queue and experience writes.
"""

from __future__ import annotations

from typing import Any

INTERNAL_PREFIXES: tuple[str, ...] = ("rsi-eval-", "evolution-eval-")
INTERNAL_SOURCES: tuple[str, ...] = ("rsi-eval", "evolution-eval")


def is_internal(value: Any) -> bool:
    """True when the identifier/label starts with an internal eval prefix."""
    text = str(value or "").strip().lower()
    if not text:
        return False
    for lead in ("req:", "task:", "proposal:", "version:", "v-"):
        if text.startswith(lead):
            text = text[len(lead):]
            break
    return text.startswith(INTERNAL_PREFIXES)


def is_internal_item(item: dict[str, Any]) -> bool:
    """True when a world item belongs to an internal eval feed."""
    if not isinstance(item, dict):
        return False
    for key in ("external_id", "id", "url", "source", "title"):
        value = str(item.get(key, "") or "").strip()
        if is_internal(value):
            return True
        lowered = value.lower()
        if any(f"/{prefix}" in lowered for prefix in INTERNAL_PREFIXES):
            return True
    return False


def is_internal_row(row: dict[str, Any], fields: tuple[str, ...] = ("req_id", "title", "source", "source_url")) -> bool:
    if not isinstance(row, dict):
        return False
    return any(is_internal(row.get(field, "")) for field in fields)


def filter_rows(rows: list[dict[str, Any]] | None, fields: tuple[str, ...] = ("req_id", "title", "source", "source_url")) -> list[dict[str, Any]]:
    return [row for row in (rows or []) if not is_internal_row(row, fields)]


def filter_items(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [item for item in (items or []) if not is_internal_item(item)]


def filter_external_requirements(rows: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Convenience wrapper: drop internal requirements before queueing."""
    return filter_rows(rows, ("req_id", "title", "source"))


def is_internal_ref(refs: Any) -> bool:
    """True when any whitespace/comma separated reference token is an internal id."""
    tokens = str(refs or "").replace(",", " ").split()
    return any(is_internal(token) for token in tokens)
