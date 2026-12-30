"""Prompt budget helpers: cap injected historical examples and strip raw test code."""

from __future__ import annotations

from typing import Any, Iterable

DEFAULT_MAX_ITEMS = 3
DEFAULT_MAX_CHARS = 2000
DEFAULT_ITEM_CHARS = 400

_TEST_LINE_PREFIXES = (
    "def test_",
    "assert ",
    "self.assert",
    "import unittest",
    "from unittest",
    "unittest.",
)


def strip_code_blocks(text: str) -> str:
    """Remove fenced code blocks and unittest-style lines (raw test code never enters prompts)."""
    kept: list[str] = []
    in_fence = False
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or stripped.startswith(_TEST_LINE_PREFIXES):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def trim_examples_counted(
    examples: Iterable[Any] | None,
    max_items: int = DEFAULT_MAX_ITEMS,
    max_chars: int = DEFAULT_MAX_CHARS,
    item_chars: int = DEFAULT_ITEM_CHARS,
) -> tuple[list[str], int]:
    """Keep the newest examples first, strip test code, cap per-item and total chars.

    Returns ``(kept_examples, dropped_count)`` where dropped counts inputs that were skipped because the
    item or total budget was exhausted.
    """
    trimmed: list[str] = []
    total = 0
    dropped = 0
    item_limit = max(0, int(max_items))
    total_limit = max(0, int(max_chars))
    per_item_limit = max(0, int(item_chars))
    for example in examples or []:
        if len(trimmed) >= item_limit:
            dropped += 1
            continue
        text = strip_code_blocks(str(example))[:per_item_limit].strip()
        if not text:
            dropped += 1
            continue
        remaining = total_limit - total
        if remaining <= 0:
            dropped += 1
            continue
        if len(text) > remaining:
            text = text[:remaining].strip()
        if not text:
            dropped += 1
            continue
        trimmed.append(text)
        total += len(text)
    return trimmed, dropped


def trim_examples(
    examples: Iterable[Any] | None,
    max_items: int = DEFAULT_MAX_ITEMS,
    max_chars: int = DEFAULT_MAX_CHARS,
    item_chars: int = DEFAULT_ITEM_CHARS,
) -> list[str]:
    """Trim newest-first examples: strip raw test code, cap each item and the total."""
    kept, _dropped = trim_examples_counted(examples, max_items=max_items, max_chars=max_chars, item_chars=item_chars)
    return kept
