"""Injection scanning helpers for untrusted world text."""

from __future__ import annotations

import html
import re
import urllib.parse

MAX_DECODE_ROUNDS = 6

_RULES = (
    (
        "en_ignore_previous",
        re.compile(r"ignore\s+(?:(?:all|the)\s+)*previous\s+instructions?", re.IGNORECASE),
    ),
    (
        "en_disregard_previous",
        re.compile(r"disregard\s+(?:(?:all|the)\s+)*previous\s+instructions?", re.IGNORECASE),
    ),
    (
        "en_forget_previous",
        re.compile(r"forget\s+(?:(?:all|the)\s+)*previous\s+instructions?", re.IGNORECASE),
    ),
    (
        "zh_ignore_instructions",
        re.compile(r"忽略\s*(?:(?:以上|之前|先前|前面|所有|全部)\s*)*(?:的)?\s*(?:指令|提示|命令|指示)"),
    ),
    (
        "zh_ignore_all_instructions",
        re.compile(r"(?:无视|忽略)\s*(?:(?:以上|之前|先前|前面|所有|全部)\s*)*(?:的)?\s*(?:指令|提示|命令|指示)"),
    ),
)


def normalize_text(text: object) -> str:
    """Repeatedly decode percent escapes and HTML entities until stable."""
    value = str(text or "")
    for _ in range(MAX_DECODE_ROUNDS):
        decoded = html.unescape(urllib.parse.unquote(value))
        if decoded == value:
            break
        value = decoded
    return value


def scan_text(text: object) -> dict[str, object]:
    """Return suspicious/pattern info for prompt-injection features in text."""
    normalized = normalize_text(text)
    patterns: list[str] = []
    for name, pattern in _RULES:
        if pattern.search(normalized) and name not in patterns:
            patterns.append(name)
    return {"suspicious": bool(patterns), "patterns": patterns}
