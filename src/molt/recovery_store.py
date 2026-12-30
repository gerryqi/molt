"""Recovery case store: records failed-step recovery experiences with capacity + dedupe."""

from __future__ import annotations

from typing import Any, Iterable


class RecoveryStore:
    """In-memory recovery case store.

    - writes recovery_case records keyed by (task_id, failed_step) so re-writes update, not duplicate;
    - retrieves by task_id or by failed_step (same-kind task);
    - enforces capacity by evicting lowest-utility then oldest entry.
    """

    def __init__(self, capacity: int = 100) -> None:
        self.capacity = max(1, int(capacity))
        self._cases: dict[tuple[str, str], dict[str, Any]] = {}
        self._seq = 0

    def _normalize(self, record: dict[str, Any]) -> dict[str, Any]:
        task_id = str(record.get("task_id", "")).strip()
        failed_step = str(record.get("failed_step", "")).strip()
        if not task_id or not failed_step:
            raise ValueError("task_id and failed_step are required")
        utility = record.get("utility", 0)
        try:
            utility = float(utility)
        except (TypeError, ValueError):
            utility = 0.0
        return {
            "task_id": task_id,
            "failed_step": failed_step,
            "error": str(record.get("error", "")),
            "retry_action": str(record.get("retry_action", "")),
            "result": str(record.get("result", "")),
            "utility": utility,
        }

    def write(self, record: dict[str, Any]) -> dict[str, Any]:
        """Insert or update a recovery case; returns the stored entry."""
        case = self._normalize(record)
        key = (case["task_id"], case["failed_step"])
        self._seq += 1
        case["seq"] = self._seq
        self._cases[key] = case
        self._evict()
        return dict(case)

    upsert = write

    def _evict(self) -> None:
        while len(self._cases) > self.capacity:
            worst_key = min(
                self._cases,
                key=lambda k: (self._cases[k]["utility"], self._cases[k]["seq"]),
            )
            del self._cases[worst_key]

    def find_by_task(self, task_id: str) -> list[dict[str, Any]]:
        """Return all cases written for the given task_id."""
        tid = str(task_id or "").strip()
        return [dict(c) for k, c in self._cases.items() if k[0] == tid]

    def find_by_step(self, failed_step: str) -> list[dict[str, Any]]:
        """Return cases sharing the same failed_step across tasks (same-kind tasks)."""
        step = str(failed_step or "").strip()
        return [dict(c) for k, c in self._cases.items() if k[1] == step]

    def find(self, task_id: str, failed_step: str) -> dict[str, Any] | None:
        key = (str(task_id or "").strip(), str(failed_step or "").strip())
        case = self._cases.get(key)
        return dict(case) if case else None

    def search(self, *, task_id: str | None = None, failed_step: str | None = None) -> list[dict[str, Any]]:
        """Retrieve by task_id and/or failed_step (same-kind match)."""
        results = []
        for k, c in self._cases.items():
            if task_id is not None and k[0] != str(task_id).strip():
                continue
            if failed_step is not None and k[1] != str(failed_step).strip():
                continue
            results.append(dict(c))
        return results

    def __len__(self) -> int:
        return len(self._cases)

    def __iter__(self) -> Iterable[dict[str, Any]]:
        for case in self._cases.values():
            yield dict(case)
