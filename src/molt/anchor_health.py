"""Anchor health pre-check: validate version anchor is within a healthy time window."""

from __future__ import annotations


def check_anchor_health(version: str, now: float, ttl: float) -> bool:
    """Return True when the version anchor is within the health window.

    Parses *version* as an integer timestamp (the anchor point).
    Returns False if parsing fails, or if ``now - anchor > ttl``.
    """
    try:
        anchor = int(version)
    except (ValueError, TypeError):
        return False
    return (now - anchor) <= ttl
