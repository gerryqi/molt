"""Failure classifier: map known failure patterns to specific category labels."""

from __future__ import annotations

from typing import Dict, List

# Registry of failure patterns -> classification labels.
# Each entry: label -> list of keywords (matched case-insensitively).
# Designed to be extensible: append new entries to expand coverage.
FAILURE_REGISTRY: Dict[str, List[str]] = {
    "injection_suspicious": ["注入", "injection"],
    "rate_limit_cooldown": ["限速", "rate_limit", "cooldown"],
    "regression_attribution": ["归因", "regression", "attribution"],
}

FALLBACK = "(未分类)"


def classify_failure(error_message: str) -> str:
    """Classify an error message into a known failure category.

    Matches keywords (case-insensitive) from FAILURE_REGISTRY.
    Returns the first matching label, or FALLBACK if none match.
    """
    text = str(error_message or "").lower()
    for label, keywords in FAILURE_REGISTRY.items():
        for kw in keywords:
            if kw.lower() in text:
                return label
    return FALLBACK
