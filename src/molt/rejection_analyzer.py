"""Rejection pattern analyzer for rules_rejected failure samples."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List


@dataclass
class RejectionPattern:
    """A single detected rejection pattern."""
    rule_id: str
    description: str
    matched_keywords: list[str] = field(default_factory=list)


# Each rule: (rule_id, description, [regex_patterns that all must appear in same text])
_RULES: list[tuple[str, str, list[str]]] = [
    (
        "scope_too_large",
        "Requirement scope is too broad or touches too many files",
        [
            r"(?i)\bscope\b.*\b(large|broad|wide|big|too)\b",
            r"(?i)\b(too)\b.*\b(scope|range|broad|large)\b",
            r"(?i)\b(scope|range)\b.*\b(too|overly|excessive)\b",
            r"(?i)\btoo\b.*\b(many|large|broad)\b.*\b(file|scope|change)\b",
            r"(?i)\b(many|all|every)\b.*\b(file|module|component)\b.*\b(change|modify|touch|edit)\b",
            r"(?i)\b(change|modif|touch|edit)\b.*\b(many|all|multiple)\b.*\b(file|module)\b",
            r"(?i)\b范围\b.*\b(过大|太大|过广|太广)\b",
            r"(?i)\b(scope)\b",
        ],
    ),
    (
        "precondition_missing",
        "Prerequisite or precondition not stated",
        [
            r"(?i)\b(precondition|prerequisite)\b.*\b(missing|lack|not\s+specified|unclear|absent)\b",
            r"(?i)\b(missing|lack|no|without)\b.*\b(precondition|prerequisite|assumption|dependency)\b",
            r"(?i)\b前置条件\b.*\b(缺失|缺少|未明确)\b",
            r"(?i)\b缺少\b.*\b(前置|前提|依赖)\b",
            r"(?i)\bdepends\b.*\bnot\b.*\bmet\b",
            r"(?i)\bmust\b.*\bfirst\b.*\b(before|prior)\b.*\b(not|no|missing)\b",
        ],
    ),
    (
        "acceptance_uncovered",
        "Acceptance criteria do not fully cover the requirement",
        [
            r"(?i)\b(acceptance|criteria|验收)\b.*\b(not\s+cover|incomplete|miss|不覆盖|未覆盖|缺少)\b",
            r"(?i)\b(not\s+covered|incomplete|insufficient|missing)\b.*\b(acceptance|criteria|test|验收)\b",
            r"(?i)\b验收(标准)?\b.*\b(未|不|缺少)\b.*\b覆盖\b",
            r"(?i)\b(requirement|need)\b.*\b(not|未)\b.*\b(verified|checked|covered|验证|覆盖)\b",
            r"(?i)\b(acceptance|criteria)\b.*\b(do(es)?\s+not|don't|fail\s+to|incomplet)\b.*\b(cover|test|verify)\b",
        ],
    ),
]


def _match_rule(text: str, patterns: list[str]) -> list[str]:
    """Return list of matched keyword phrases for a rule."""
    matched: list[str] = []
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            matched.append(m.group(0))
    return matched


def analyze(descriptions: list[str]) -> List[RejectionPattern]:
    """Analyze rejection sample descriptions and return detected patterns.

    Args:
        descriptions: list of sample description strings (e.g. 3 failure examples).

    Returns:
        Non-empty list of RejectionPattern objects, each with a rule_id field.
    """
    combined = "\n".join(descriptions)
    results: List[RejectionPattern] = []
    for rule_id, desc, patterns in _RULES:
        matched = _match_rule(combined, patterns)
        if matched:
            results.append(RejectionPattern(rule_id=rule_id, description=desc, matched_keywords=matched))
    # Fallback: if no rule matched, return a generic pattern to ensure non-empty
    if not results and descriptions:
        results.append(RejectionPattern(rule_id="unknown", description="No known pattern detected", matched_keywords=[]))
    return results
