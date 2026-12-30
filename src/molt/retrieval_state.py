"""Explicit retrieval state for Artisan: dedupe explored regions and guard termination."""

from __future__ import annotations

from typing import Any


class RetrievalState:
    """Track explored (path, symbol) pairs and verified candidates/hypotheses.

    - add(path, symbol): first visit returns duplicate=False and records the pair;
      a repeated visit returns duplicate=True and removes it from the explored list.
    - mark_verified(...): mark a candidate or hypothesis as verified.
    - can_stop(): False until at least one verified candidate/hypothesis exists.
    """

    def __init__(self) -> None:
        self._explored: list[tuple[str, str]] = []
        self._visited: set[tuple[str, str]] = set()
        self._verified: set[tuple[str, str]] = set()

    @property
    def explored(self) -> list[tuple[str, str]]:
        return list(self._explored)

    @property
    def verified(self) -> list[tuple[str, str]]:
        return list(self._verified)

    def add(self, path: str, symbol: str = "") -> dict[str, Any]:
        key = (str(path or ""), str(symbol or ""))
        if key in self._visited:
            self._explored = [item for item in self._explored if item != key]
            return {"duplicate": True, "path": key[0], "symbol": key[1]}
        self._visited.add(key)
        self._explored.append(key)
        return {"duplicate": False, "path": key[0], "symbol": key[1]}

    def mark_verified(self, path: str, symbol: str = "") -> dict[str, Any]:
        key = (str(path or ""), str(symbol or ""))
        self._verified.add(key)
        return {"verified": True, "path": key[0], "symbol": key[1]}

    def can_stop(self) -> bool:
        return bool(self._verified)
