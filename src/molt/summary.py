"""Compact summary feed for the console (`/api/v1/summary`).

The payload is kept small enough for a 2-second poll and carries ``schema_version`` (API contract version;
breaking field changes bump it). Detailed listings are served by paginated endpoints (F1).
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Any

from . import sandbox
from .budget import daily_budget, day_cap, source_budget, token_cap, tokens_by_purpose, tokens_used_today
from .config import Settings
from .ledger import SCHEMA_VERSION, Ledger

API_SCHEMA_VERSION = 1
PRODUCT_VERSION = "1.7.0"
ROLES = ("scout", "steward", "artisan")
HEARTBEAT_MAX_AGE = {"scout": 420.0, "steward": 120.0, "artisan": 120.0}
RECENT_EVENTS = 8


def _activity(data: dict[str, Any] | None) -> dict[str, Any]:
    if not data:
        return {"phase": "", "doing": "", "detail": "", "age": None}
    return {
        "phase": str(data.get("phase", ""))[:40],
        "doing": str(data.get("doing", ""))[:120],
        "detail": str(data.get("detail", ""))[:160],
        "age": data.get("age"),
    }


def _event_summary(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
    except ValueError:
        return text[:120]
    return json.dumps(data, ensure_ascii=False)[:120]



GATE_ACTIONS = ("proof_gate", "web_gate", "second_opinion")
GATE_WINDOW_DAYS = 7


def gate_stats(led: Ledger, *, now: float | None = None, days: int = GATE_WINDOW_DAYS) -> dict[str, dict[str, int]]:
    """Gate activity for the console: per action -> {"ran": n, "rejected": m} inside the window."""
    now = time.time() if now is None else float(now)
    cutoff = datetime.fromtimestamp(now - days * 86400, tz=timezone.utc).isoformat(timespec="seconds")
    placeholders = ", ".join("?" for _ in GATE_ACTIONS)
    rows = led.rows(
        f"SELECT action, details_json FROM events WHERE action IN ({placeholders}) AND ts >= ?",
        (*GATE_ACTIONS, cutoff),
    )
    stats: dict[str, dict[str, int]] = {action: {"ran": 0, "rejected": 0} for action in GATE_ACTIONS}
    for row in rows:
        action = str(row["action"])
        try:
            details = json.loads(row["details_json"] or "{}")
        except ValueError:
            details = {}
        if not isinstance(details, dict):
            details = {}
        item = stats.setdefault(action, {"ran": 0, "rejected": 0})
        item["ran"] += 1
        if action == "second_opinion":
            rejected = bool(details.get("available")) and not bool(details.get("satisfied"))
        else:
            rejected = details.get("ok") is False and not details.get("skipped")
        if rejected:
            item["rejected"] += 1
    return stats


def collect_summary(
    settings: Settings, *, now: float | None = None, workspace: str | None = None
) -> dict[str, Any]:
    now = time.time() if now is None else float(now)
    ws = str(workspace or "self")
    scope_sql = " WHERE workspace_id = ?"
    scope_arg: tuple[Any, ...] = (ws,)
    led = Ledger(settings.ledger_path)
    try:
        roles: dict[str, Any] = {}
        for role in ROLES:
            beat = sandbox.read_heartbeat(led, role, workspace_id=ws)
            age = round(now - beat[1], 1) if beat else None
            roles[role] = {
                "online": age is not None and age <= HEARTBEAT_MAX_AGE[role],
                "heartbeat_age": age,
                "activity": _activity(sandbox.read_activity(led, role, workspace_id=ws)),
            }
        req_counts: dict[str, int] = {}
        for row in led.rows(f"SELECT status, COUNT(*) AS n FROM requirements{scope_sql} GROUP BY status", scope_arg):
            req_counts[str(row["status"])] = int(row["n"])
        task_counts: dict[str, int] = {}
        for row in led.rows(f"SELECT status, COUNT(*) AS n FROM tasks{scope_sql} GROUP BY status", scope_arg):
            task_counts[str(row["status"])] = int(row["n"])
        events = [
            {
                "id": int(row["id"]),
                "ts": row["ts"],
                "actor": row["actor"],
                "action": row["action"],
                "entity": row["entity"],
                "summary": _event_summary(row.get("details_json", "")),
            }
            for row in led.rows(
                f"SELECT id, ts, actor, action, entity, details_json FROM events{scope_sql}"
                " ORDER BY id DESC LIMIT ?",
                (*scope_arg, RECENT_EVENTS),
            )
        ]
        halted = led.get_meta("molt_halted", "") == "1"
        ver = (lambda key: led.get_meta(key, "")) if ws == "self" else (lambda key: "")
        meta = {
            "active_version": ver("active_version"),
            "previous_version": ver("previous_version"),
            "pending_version": ver("pending_version"),
            "deploy_failed": ver("deploy_failed"),
            "halted": halted,
            "halt_reason": led.get_meta("molt_halt_reason", ""),
            "halt_since": led.get_meta("molt_halt_since", ""),
        }
        knowledge_count = int(
            led.rows(f"SELECT COUNT(*) AS n FROM knowledge{scope_sql}", scope_arg)[0]["n"] or 0
        )
        failure_classes: dict[str, int] = {}
        for row in led.rows(
            "SELECT failure_class, COUNT(*) AS n FROM tasks WHERE failure_class != '' GROUP BY failure_class"
        ):
            failure_classes[str(row["failure_class"])] = int(row["n"])
        llm_budget = daily_budget(settings.state_dir, day_cap(settings, led), now=now)
        budget = {
            "llm": {
                **llm_budget.snapshot(),
                "tokens_used": tokens_used_today(led),
                "tokens_cap": token_cap(settings, led),
                "by_purpose": tokens_by_purpose(led),
            },
            "sources": source_budget(settings.state_dir, now=now).view(now=now),
            "failure_classes": failure_classes,
            "gates": gate_stats(led, now=now),
        }
        return {
            "schema_version": API_SCHEMA_VERSION,
            "product_version": PRODUCT_VERSION,
            "ledger_schema_version": SCHEMA_VERSION,
            "generated_at": datetime.fromtimestamp(now).astimezone().replace(microsecond=0).isoformat(),
            "server_time": int(now),
            "audit_valid": bool(led.verify_audit()),
            "meta": meta,
            "counts": {
                "requirements": req_counts,
                "tasks": task_counts,
                "knowledge": knowledge_count,
            },
            "roles": roles,
            "recent_events": events,
            "budget": budget,
        }
    finally:
        led.close()


def dumps_body(payload: dict[str, Any]) -> str:
    """Stable compact JSON for the wire (sorted keys, no whitespace)."""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def etag_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Copy of the payload without per-request volatile fields used for the ETag signature."""
    clone = json.loads(json.dumps(payload, ensure_ascii=False))
    clone.pop("generated_at", None)
    clone.pop("server_time", None)
    for role in (clone.get("roles") or {}).values():
        if isinstance(role, dict):
            role.pop("heartbeat_age", None)
            activity = role.get("activity")
            if isinstance(activity, dict):
                activity.pop("age", None)
    return clone


def summary_etag(payload_or_body: dict[str, Any] | str) -> str:
    """ETag over the stable part of the payload so unchanged state yields 304 between polls."""
    if isinstance(payload_or_body, str):
        body = payload_or_body
    else:
        body = dumps_body(etag_payload(payload_or_body))
    return '"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16] + '"'
