"""Verbatim evidence check for acceptance verdicts (pure function).

Quotes are compared against artifact text after normalizing line endings (Windows artifacts use CRLF while
models quote LF) and, as a fallback, after collapsing whitespace runs (line wraps / indentation). The text
itself must still be word-for-word present in the artifact.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

_ARTIFACT_ALIASES = {
    "tests": "tests.log",
    "test": "tests.log",
    "tests.log": "tests.log",
    "log": "tests.log",
    "logs": "tests.log",
    "diff": "diff.patch",
    "patch": "diff.patch",
    "diff.patch": "diff.patch",
}


def _artifact_text(artifact_texts: Mapping[str, Any] | None, name: str) -> str:
    if not isinstance(artifact_texts, Mapping):
        return ""
    key = name
    if key not in artifact_texts:
        alias = _ARTIFACT_ALIASES.get(name.strip().lower())
        if alias and alias in artifact_texts:
            key = alias
        else:
            for suffix in (".log", ".patch"):
                candidate = f"{name}{suffix}"
                if candidate in artifact_texts:
                    key = candidate
                    break
    value = artifact_texts.get(key, "")
    return "" if value is None else str(value)


def _normalized(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _collapsed(text: str) -> str:
    return re.sub(r"\s+", " ", _normalized(text)).strip()


def _diff_stripped_collapsed(text: str) -> str:
    lines = [re.sub(r"^[+\-](?!\+\+|--) ?", "", line) for line in _normalized(text).splitlines()]
    return _collapsed("\n".join(lines))


def _quote_found(quote: str, text: str) -> bool:
    normalized_quote = _normalized(quote).strip()
    if not normalized_quote:
        return True
    if normalized_quote in _normalized(text):
        return True
    collapsed_quote = _collapsed(quote)
    if not collapsed_quote:
        return False
    if collapsed_quote in _collapsed(text):
        return True
    return collapsed_quote in _diff_stripped_collapsed(text)


def check_verdict_evidence(
    verdict: Any, artifact_texts: Mapping[str, Any] | None
) -> list[str]:
    """Return ids of items whose quote is not present in its artifact text (modulo line endings/whitespace)."""
    items = verdict.get("items", []) if isinstance(verdict, Mapping) else []
    unverified: list[str] = []
    for item in items or []:
        if not isinstance(item, Mapping):
            continue
        quote = item.get("quote")
        if quote is None or quote == "":
            continue
        artifact = str(item.get("artifact", "") or "")
        text = _artifact_text(artifact_texts, artifact)
        if not _quote_found(str(quote), text):
            unverified.append(str(item.get("id", "")))
    return unverified


_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}")


def repair_quotes(verdict: Any, artifact_texts: Mapping[str, Any] | None) -> list[str]:
    """Replace paraphrased evidence quotes with the verbatim artifact line they describe.

    The reviewer model sometimes writes a summary sentence ("world.py 中 evaluate_deploy_threshold
    计算差值…") instead of copying a line.  This deterministic pass looks at the item's own
    artifact, scores lines by shared code identifiers, and swaps in the best verbatim line.
    It never changes a verdict's ``satisfied`` flag; the caller re-runs ``check_verdict_evidence``
    and only then accepts.  Returns the ids that were rewritten.
    """
    items = verdict.get("items", []) if isinstance(verdict, Mapping) else []
    unverified = set(check_verdict_evidence(verdict, artifact_texts))
    repaired: list[str] = []
    for item in items or []:
        if not isinstance(item, Mapping):
            continue
        item_id = str(item.get("id", ""))
        if item_id not in unverified:
            continue
        quote = str(item.get("quote", "") or "")
        tokens = {tok.lower() for tok in _IDENT_RE.findall(quote)}
        if len(tokens) < 2:
            continue
        text = _artifact_text(artifact_texts, str(item.get("artifact", "") or ""))
        best_line, best_score = "", 0
        for line in _normalized(text).splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            low = stripped.lower()
            score = sum(1 for tok in tokens if tok in low)
            if score > best_score and len(stripped) <= 400:
                best_line, best_score = stripped, score
        distinctive = any(
            tok in best_line.lower() and len(tok) >= 8 for tok in tokens
        ) if best_line else False
        if best_line and (best_score >= 2 or distinctive):
            item["quote"] = best_line  # type: ignore[index]
            repaired.append(item_id)
    return repaired
