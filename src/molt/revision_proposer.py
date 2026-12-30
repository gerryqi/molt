"""Generate skill/prompt revision proposals from 选择错误 recovery cases, gated by tests."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Callable

SELECTION_ERROR_KIND = "选择错误"

# B-05 proposal state machine constants
PROPOSAL_STATUSES = (
    "proposed",
    "evaluating",
    "evaluated_pass",
    "evaluated_fail",
    "promoted",
    "rejected",
    "rolled_back",
)
ACTIVE_PROPOSAL_STATUSES = ("proposed", "evaluating", "evaluated_pass")
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "proposed": {"evaluating", "evaluated_fail", "rejected", "rolled_back"},
    "evaluating": {"evaluated_pass", "evaluated_fail", "rejected"},
    "evaluated_pass": {"rejected", "evaluated_fail"},
    "evaluated_fail": {"rejected", "rolled_back"},
    "promoted": {"rolled_back"},
    "rejected": set(),
    "rolled_back": set(),
}
DEFAULT_MAX_GENERATION = 3
DEFAULT_COOLDOWN_SECONDS = 3600


def _skill_revision(case: dict[str, Any]) -> dict[str, Any]:
    failed_step = str(case.get("failed_step", "") or "")
    retry_action = str(case.get("retry_action", "") or "")
    error = str(case.get("error", "") or "")
    return {
        "kind": "selection_error",
        "skill": failed_step or "unknown_skill",
        "failure_kind": SELECTION_ERROR_KIND,
        "description": f"当遇到 {error} 时，应改为：{retry_action}",
        "source_task_id": str(case.get("task_id", "") or ""),
        "evidence": {
            "failed_step": failed_step,
            "retry_action": retry_action,
            "error": error,
        },
    }


def _gate_passed(result: Any) -> bool:
    if isinstance(result, dict):
        return bool(result.get("passed", result.get("ok", False)))
    return bool(result)


def propose_skill_revision(
    cases: list[dict[str, Any]],
    gate: Callable[[dict[str, Any]], Any],
    writer: Callable[[dict[str, Any]], Any],
) -> dict[str, Any] | None:
    """Build a skill-description revision proposal from 选择错误 cases.

    Only cases whose failure_kind equals 选择错误 contribute. The proposal must
    pass `gate(proposal)` before `writer(proposal)` persists it; a rejected
    proposal returns None and never invokes the writer.
    """
    selected = [
        c
        for c in (cases or [])
        if isinstance(c, dict) and c.get("failure_kind") == SELECTION_ERROR_KIND
    ]
    if not selected:
        return None
    revisions = [_skill_revision(c) for c in selected]
    proposal: dict[str, Any] = {
        "kind": "selection_error",
        "failure_kind": SELECTION_ERROR_KIND,
        "count": len(revisions),
        "revisions": revisions,
        "summary": f"针对 {len(revisions)} 条选择错误案例修订技能描述",
    }
    if not _gate_passed(gate(proposal)):
        return None
    writer(proposal)
    return proposal


# --- B-05 proposal state machine -------------------------------------------


def _coerce_now(value: datetime | float | int | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_ts(raw: str) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class ProposalStateMachine:
    """CAS-guarded proposal state machine (B-05).

    Guarantees:
      * single-flight: at most one active (proposed/evaluating) proposal per key (DB partial unique index);
      * cooldown: no new proposal for a key within ``cooldown_seconds`` of the last non-rolled-back row;
      * max_generation: at most ``max_generation`` non-rolled-back proposals per key;
      * rollback only the current active promoted proposal, and a rolled_back row does not consume a generation.
    """

    def __init__(
        self,
        ledger: Any,
        *,
        max_generation: int = DEFAULT_MAX_GENERATION,
        cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
    ) -> None:
        self.ledger = ledger
        self.max_generation = max(1, int(max_generation))
        self.cooldown_seconds = max(0, int(cooldown_seconds))

    def proposals(self, key: str | None = None) -> list[dict[str, Any]]:
        if key is None:
            rows = self.ledger.rows("SELECT * FROM proposals ORDER BY id")
        else:
            rows = self.ledger.rows("SELECT * FROM proposals WHERE key = ? ORDER BY id", (key,))
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item.get("payload_json") or "{}")
            except ValueError:
                item["payload"] = {}
            out.append(item)
        return out

    def _audit(self, action: str, proposal_id: int, details: dict[str, Any]) -> None:
        audit = getattr(self.ledger, "audit", None)
        if callable(audit):
            audit("steward", action, f"proposal:{proposal_id}", details)

    def try_begin(
        self, key: str, *, payload: dict[str, Any] | None = None, now: datetime | float | None = None
    ) -> dict[str, Any]:
        """CAS claim a new proposal slot for ``key``."""
        key = str(key or "").strip()
        if not key:
            return {"allowed": False, "reason": "empty_key", "proposal_id": 0, "generation": 0}
        current = _coerce_now(now)
        rows = self.proposals(key)
        active = next((row for row in rows if row["status"] in ACTIVE_PROPOSAL_STATUSES), None)
        if active is not None:
            return {
                "allowed": False,
                "reason": "single_flight",
                "proposal_id": int(active["id"]),
                "generation": int(active["generation"]),
            }
        consumed = [row for row in rows if row["status"] != "rolled_back"]
        max_gen = max((int(row["generation"]) for row in consumed), default=0)
        if consumed and self.cooldown_seconds:
            latest_row = max(consumed, key=lambda row: _parse_ts(row["updated_at"]) or _parse_ts(row["created_at"]) or current)
            latest_ts = _parse_ts(latest_row["updated_at"]) or _parse_ts(latest_row["created_at"])
            if latest_ts is not None:
                elapsed = (current - latest_ts).total_seconds()
                if 0 <= elapsed < self.cooldown_seconds:
                    return {
                        "allowed": False,
                        "reason": "cooldown",
                        "proposal_id": 0,
                        "generation": max_gen,
                        "retry_after": int(self.cooldown_seconds - elapsed),
                    }
        if max_gen >= self.max_generation:
            return {"allowed": False, "reason": "max_generation", "proposal_id": 0, "generation": max_gen}
        next_gen = max_gen + 1
        iso = current.isoformat(timespec="seconds")
        payload_json = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True)
        proposal_id = 0
        for attempt in range(5):
            try:
                self.ledger.conn.execute(
                    "INSERT INTO proposals(key, status, generation, active, payload_json, created_at, updated_at)"
                    " VALUES (?, 'proposed', ?, 0, ?, ?, ?)",
                    (key, next_gen, payload_json, iso, iso),
                )
                self.ledger.conn.commit()
                proposal_id = int(self.ledger.conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"])
                break
            except sqlite3.IntegrityError:
                self.ledger.conn.rollback()
                existing = next((row for row in self.proposals(key) if row["status"] in ACTIVE_PROPOSAL_STATUSES), None)
                return {
                    "allowed": False,
                    "reason": "single_flight",
                    "proposal_id": int(existing["id"]) if existing else 0,
                    "generation": int(existing["generation"]) if existing else max_gen,
                }
            except sqlite3.OperationalError:
                self.ledger.conn.rollback()
                time.sleep(0.05 * (attempt + 1))
        if not proposal_id:
            return {"allowed": False, "reason": "single_flight", "proposal_id": 0, "generation": max_gen}
        self._audit("proposal_created", proposal_id, {"key": key, "generation": next_gen, "status": "proposed"})
        return {"allowed": True, "reason": "", "proposal_id": proposal_id, "generation": next_gen, "status": "proposed"}

    def update_payload(self, proposal_id: int, payload: dict[str, Any]) -> bool:
        cur = self.ledger.conn.execute(
            "UPDATE proposals SET payload_json = ? WHERE id = ?",
            (json.dumps(payload, ensure_ascii=False, sort_keys=True), int(proposal_id)),
        )
        self.ledger.conn.commit()
        return bool(getattr(cur, "rowcount", 0))

    def transition(
        self,
        proposal_id: int,
        status: str,
        *,
        expected: str | None = None,
        now: datetime | float | None = None,
    ) -> bool:
        """CAS transition; fails when the row status changed or the edge is not allowed."""
        if status not in PROPOSAL_STATUSES:
            return False
        row = next((item for item in self.proposals() if int(item["id"]) == int(proposal_id)), None)
        if row is None:
            return False
        current_status = str(row["status"])
        if expected is not None and current_status != expected:
            return False
        if status not in ALLOWED_TRANSITIONS.get(current_status, set()):
            return False
        iso = _coerce_now(now).isoformat(timespec="seconds")
        cur = self.ledger.conn.execute(
            "UPDATE proposals SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
            (status, iso, int(proposal_id), current_status),
        )
        self.ledger.conn.commit()
        if not getattr(cur, "rowcount", 0):
            return False
        self._audit(
            "proposal_status",
            proposal_id,
            {"key": row["key"], "generation": row["generation"], "from": current_status, "to": status},
        )
        return True

    def promote(
        self,
        proposal_id: int,
        *,
        expected: str = "evaluated_pass",
        now: datetime | float | None = None,
    ) -> bool:
        """Promote the given proposal to the single active version for its key."""
        row = next((item for item in self.proposals() if int(item["id"]) == int(proposal_id)), None)
        if row is None or str(row["status"]) != expected:
            return False
        if expected not in ("evaluated_pass",):
            return False
        iso = _coerce_now(now).isoformat(timespec="seconds")
        try:
            self.ledger.conn.execute(
                "UPDATE proposals SET active = 0, updated_at = ? WHERE key = ? AND active = 1",
                (iso, row["key"]),
            )
            cur = self.ledger.conn.execute(
                "UPDATE proposals SET status = 'promoted', active = 1, updated_at = ? WHERE id = ? AND status = ?",
                (iso, int(proposal_id), expected),
            )
            if not getattr(cur, "rowcount", 0):
                self.ledger.conn.rollback()
                return False
            self.ledger.conn.commit()
        except Exception:
            self.ledger.conn.rollback()
            return False
        self._audit("proposal_promoted", proposal_id, {"key": row["key"], "generation": row["generation"]})
        return True

    def rollback(self, proposal_id: int, *, now: datetime | float | None = None) -> dict[str, Any]:
        """Roll back only the current active promoted proposal; frees its generation."""
        row = next((item for item in self.proposals() if int(item["id"]) == int(proposal_id)), None)
        if row is None:
            return {"ok": False, "reason": "not_found", "proposal_id": int(proposal_id)}
        if str(row["status"]) != "promoted":
            return {"ok": False, "reason": "not_promoted", "proposal_id": int(proposal_id)}
        if not int(row.get("active") or 0):
            return {"ok": False, "reason": "not_current_active", "proposal_id": int(proposal_id)}
        iso = _coerce_now(now).isoformat(timespec="seconds")
        cur = self.ledger.conn.execute(
            "UPDATE proposals SET status = 'rolled_back', active = 0, updated_at = ?"
            " WHERE id = ? AND status = 'promoted' AND active = 1",
            (iso, int(proposal_id)),
        )
        self.ledger.conn.commit()
        if not getattr(cur, "rowcount", 0):
            return {"ok": False, "reason": "not_current_active", "proposal_id": int(proposal_id)}
        self._audit(
            "proposal_rolled_back",
            proposal_id,
            {"key": row["key"], "generation": row["generation"], "generation_freed": True},
        )
        return {"ok": True, "reason": "", "proposal_id": int(proposal_id), "generation": int(row["generation"])}

    def _rows_for_requirement(self, req_id: str, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        target = str(req_id or "").strip()
        if not target:
            return []
        matched: list[dict[str, Any]] = []
        for row in self.proposals():
            if row["status"] not in statuses:
                continue
            payload = row.get("payload") or {}
            children = payload.get("children") or []
            if (
                children and target in [str(child) for child in children]
                or str(payload.get("req_id", "")) == target
                or str(payload.get("parent", "")) == target
            ):
                matched.append(row)
        return matched

    def promote_for_requirement(
        self, req_id: str, *, now: datetime | float | None = None
    ) -> dict[str, Any]:
        """Promote the active proposal whose payload references a deployed requirement."""
        rows = self._rows_for_requirement(req_id, ("evaluating", "evaluated_pass"))
        if not rows:
            return {"ok": False, "reason": "not_found", "proposal_id": 0}
        row = rows[-1]
        proposal_id = int(row["id"])
        if row["status"] == "evaluating":
            self.transition(proposal_id, "evaluated_pass", expected="evaluating", now=now)
        ok = self.promote(proposal_id, expected="evaluated_pass", now=now)
        return {"ok": ok, "reason": "" if ok else "promote_failed", "proposal_id": proposal_id}

    def reject_for_requirement(
        self, req_id: str, *, reason: str = "deploy_failed", now: datetime | float | None = None
    ) -> dict[str, Any]:
        """Close the active proposal associated with a requirement whose deployment failed."""
        rows = self._rows_for_requirement(req_id, ("proposed", "evaluating", "evaluated_pass"))
        if not rows:
            return {"ok": False, "reason": "not_found", "proposal_id": 0}
        row = rows[-1]
        proposal_id = int(row["id"])
        current_status = str(row["status"])
        ok = self.transition(proposal_id, "rejected", expected=current_status, now=now)
        if ok:
            self._audit("proposal_rejected", proposal_id, {"key": row["key"], "reason": reason})
        return {"ok": ok, "reason": "" if ok else "reject_failed", "proposal_id": proposal_id}

    def rollback_for_requirement(
        self, req_id: str, *, now: datetime | float | None = None
    ) -> dict[str, Any]:
        """Roll back the current active promoted proposal associated with a failed requirement."""
        rows = self._rows_for_requirement(req_id, ("promoted",))
        if not rows:
            return {"ok": False, "reason": "not_found", "proposal_id": 0}
        row = rows[-1]
        result = self.rollback(int(row["id"]), now=now)
        result["proposal_id"] = int(row["id"])
        return result
