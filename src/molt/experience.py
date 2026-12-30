"""Three-layer experience memory: Episode -> Lesson -> Workflow (B-06).

* Episode: a single failure/recovery trace; stored for audit only and never injected into prompts.
* Lesson: requires >= 2 independent evidence ids (or an operator-authored entry). Episodes sharing a
  key auto-promote to a lesson once enough distinct evidence accumulates.
* Workflow: requires >= 4 distinct evidence ids; a lesson is upgraded to a reusable workflow.
* Decay / expiry: expired rows (``expires_at`` or lesson 30d / workflow 90d TTL) stop being injected.
* Conflicts: contradictory content for the same key lands in ``knowledge_conflicts`` for review.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from . import internal_tasks, ledger as ledger_module, runtime_settings, workspace

LAYERS = ("episode", "lesson", "workflow")
MIN_LESSON_EVIDENCE = 2
MIN_WORKFLOW_EVIDENCE = 4
DECAY_TTL_DAYS = {"lesson": 30, "workflow": 90}
STALE_RATIO = 0.5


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


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _audit(led: Any, action: str, entity: str, details: dict[str, Any]) -> None:
    audit = getattr(led, "audit", None)
    if callable(audit):
        audit("experience", action, entity, details)


def layer_of(row: dict[str, Any]) -> str:
    kind = str(row.get("kind", "") or "")
    return kind if kind in LAYERS else "other"


def refs_tokens(refs: Any) -> list[str]:
    raw = str(refs or "").replace(",", " ")
    seen: list[str] = []
    for token in raw.split():
        token = token.strip()
        if token and token not in seen:
            seen.append(token)
    return seen


def evidence_tokens(refs: Any, key: str = "") -> list[str]:
    key_token = str(key or "").strip()
    out: list[str] = []
    for token in refs_tokens(refs):
        if token == key_token or token.startswith("evidence:"):
            continue
        if token not in out:
            out.append(token)
    return out


def decay_state(row: dict[str, Any], now: datetime | float | None = None) -> str:
    current = _coerce_now(now)
    if ledger_module.is_knowledge_expired(str(row.get("expires_at", "") or ""), current):
        return "expired"
    layer = layer_of(row)
    ttl_days = DECAY_TTL_DAYS.get(layer)
    created = _parse_ts(str(row.get("created_at", "") or ""))
    if ttl_days and created is not None:
        age_days = (current - created).total_seconds() / 86400.0
        if age_days > ttl_days:
            return "expired"
        if age_days > ttl_days * STALE_RATIO:
            return "stale"
    return "fresh"


def annotate(row: dict[str, Any], now: datetime | float | None = None, *, conflict_open: int = 0) -> dict[str, Any]:
    layer = layer_of(row)
    current = _coerce_now(now)
    decay = decay_state(row, current)
    key_hint = ""
    tokens = refs_tokens(row.get("refs"))
    if tokens:
        key_hint = tokens[0]
    return {
        "layer": layer,
        "decay_state": decay,
        "evidence_count": len(evidence_tokens(row.get("refs"), key_hint)),
        "prompt_safe": bool(decay != "expired" and ledger_module.knowledge_prompt_safe(row, current)),
        "conflict_open": int(conflict_open),
    }


def _key_filter(led: Any, key: str) -> list[dict[str, Any]]:
    # Workspace-scoped (1.6.1): episodes/lessons of one workspace must never be
    # promoted into another workspace's lesson layer.
    rows = led.rows(
        "SELECT * FROM knowledge WHERE kind IN ('episode', 'lesson', 'workflow')"
        " AND workspace_id = ? ORDER BY id",
        (workspace.current_id(),),
    )
    matched: list[dict[str, Any]] = []
    for row in rows:
        tokens = refs_tokens(row.get("refs"))
        if key in tokens:
            matched.append(row)
    return matched


def record_conflict(led: Any, *, topic: str, old_id: int, new_id: int, reason: str = "contradictory_content") -> int:
    created = _utcnow()
    cur = led.conn.execute(
        "INSERT INTO knowledge_conflicts(topic, old_id, new_id, reason, resolved, created_at) VALUES (?, ?, ?, ?, 0, ?)",
        (topic, int(old_id), int(new_id), reason, created),
    )
    led.conn.commit()
    conflict_id = int(cur.lastrowid or 0)
    _audit(
        led,
        "experience_conflict",
        f"knowledge:{new_id}",
        {"topic": topic, "old_id": int(old_id), "new_id": int(new_id), "reason": reason, "conflict_id": conflict_id},
    )
    return conflict_id


def list_conflicts(led: Any, *, unresolved_only: bool = True) -> list[dict[str, Any]]:
    where = " WHERE resolved = 0" if unresolved_only else ""
    return led.rows(f"SELECT * FROM knowledge_conflicts{where} ORDER BY id DESC")


def resolve_conflicts(led: Any) -> int:
    """Mark open conflicts resolved, preferring newer / higher-layer rows."""
    open_rows = list_conflicts(led, unresolved_only=True)
    if not open_rows:
        return 0
    for row in open_rows:
        old = next((item for item in led.rows("SELECT id, kind, created_at FROM knowledge WHERE id = ?", (row["old_id"],))), None)
        new = next((item for item in led.rows("SELECT id, kind, created_at FROM knowledge WHERE id = ?", (row["new_id"],))), None)
        winner = "new"
        order = {"episode": 0, "lesson": 1, "workflow": 2}
        if old and new:
            if order.get(str(new["kind"]), -1) < order.get(str(old["kind"]), -1):
                winner = "old"
        led.conn.execute("UPDATE knowledge_conflicts SET resolved = 1 WHERE id = ?", (row["id"],))
        led.conn.commit()
        _audit(led, "experience_conflict_resolved", f"conflict:{row['id']}", {"winner": winner, "topic": row["topic"]})
    return len(open_rows)


def _check_contradiction(led: Any, *, key: str, content: str) -> int | None:
    """Flag conflicting settled knowledge (lesson/workflow) for the same key; episodes are traces."""
    if not key:
        return None
    for row in reversed(_key_filter(led, key)):
        if row.get("kind") not in ("lesson", "workflow"):
            continue
        if str(row.get("content", "")).strip() == content.strip():
            continue
        return record_conflict(led, topic=key, old_id=int(row["id"]), new_id=0)
    return None


def _write(
    led: Any,
    content: str,
    *,
    kind: str,
    key: str,
    refs: str,
    source: str,
    trust: str | None = None,
    now: datetime | float | None = None,
) -> int:
    current = _coerce_now(now)
    conflict_id = _check_contradiction(led, key=key, content=content)
    kid = led.add_knowledge(content, kind=kind, refs=refs, trust=trust, source=source)
    if conflict_id:
        led.conn.execute("UPDATE knowledge_conflicts SET new_id = ? WHERE id = ?", (int(kid), int(conflict_id)))
        led.conn.commit()
    _audit(
        led,
        "experience_recorded",
        f"knowledge:{kid}",
        {"kind": kind, "key": key, "source": source, "decay": decay_state({"kind": kind, "expires_at": "", "created_at": current.isoformat()}, current)},
    )
    return int(kid)


def _evidence_count_from_rows(rows: list[dict[str, Any]], key: str) -> list[str]:
    evidence: list[str] = []
    for row in rows:
        for token in evidence_tokens(row.get("refs"), key):
            if token not in evidence:
                evidence.append(token)
    return evidence


def record_lesson(
    led: Any,
    content: str,
    *,
    key: str = "",
    evidence_ids: list[str] | tuple[str, ...] = (),
    source: str = "steward",
    now: datetime | float | None = None,
) -> dict[str, Any]:
    """Record a lesson; requires >= 2 independent evidence ids or an operator source."""
    if internal_tasks.is_internal(key) or any(internal_tasks.is_internal(item) for item in evidence_ids):
        return {"created": False, "kind": "lesson", "reason": "internal_prefix"}
    evidence = []
    for item in evidence_ids:
        text = str(item or "").strip()
        if text and text not in evidence:
            evidence.append(text)
    if source != "operator" and len(evidence) < MIN_LESSON_EVIDENCE:
        return {
            "created": False,
            "kind": "lesson",
            "reason": "insufficient_evidence",
            "evidence_count": len(evidence),
        }
    refs = " ".join([token for token in [str(key).strip(), f"evidence:{len(evidence)}", *evidence] if token])
    trust = "operator" if source == "operator" else "internal_verified"
    try:
        kid = _write(led, content, kind="lesson", key=key, refs=refs, source=source, trust=trust, now=now)
    except ValueError as exc:
        return {"created": False, "kind": "lesson", "reason": f"rejected:{exc}", "evidence_count": len(evidence)}
    _audit(led, "experience_promoted", f"knowledge:{kid}", {"to": "lesson", "key": key, "evidence": len(evidence)})
    return {"created": True, "kind": "lesson", "knowledge_id": kid, "evidence_count": len(evidence)}


def record_workflow(
    led: Any,
    content: str,
    *,
    key: str = "",
    evidence_ids: list[str] | tuple[str, ...] = (),
    source: str = "steward",
    now: datetime | float | None = None,
) -> dict[str, Any]:
    """Record a reusable workflow; requires >= 4 independent evidence ids or an operator source."""
    if internal_tasks.is_internal(key) or any(internal_tasks.is_internal(item) for item in evidence_ids):
        return {"created": False, "kind": "workflow", "reason": "internal_prefix"}
    evidence = []
    for item in evidence_ids:
        text = str(item or "").strip()
        if text and text not in evidence:
            evidence.append(text)
    if source != "operator" and len(evidence) < MIN_WORKFLOW_EVIDENCE:
        return {
            "created": False,
            "kind": "workflow",
            "reason": "insufficient_evidence",
            "evidence_count": len(evidence),
        }
    refs = " ".join([token for token in [str(key).strip(), f"evidence:{len(evidence)}", *evidence] if token])
    trust = "operator" if source == "operator" else "internal_verified"
    try:
        kid = _write(led, content, kind="workflow", key=key, refs=refs, source=source, trust=trust, now=now)
    except ValueError as exc:
        return {"created": False, "kind": "workflow", "reason": f"rejected:{exc}", "evidence_count": len(evidence)}
    _audit(led, "experience_promoted", f"knowledge:{kid}", {"to": "workflow", "key": key, "evidence": len(evidence)})
    return {"created": True, "kind": "workflow", "knowledge_id": kid, "evidence_count": len(evidence)}


def _promote_key(led: Any, key: str, *, now: datetime | float | None = None) -> dict[str, Any] | None:
    if not key:
        return None
    rows = _key_filter(led, key)
    episodes = [row for row in rows if row["kind"] == "episode"]
    if not episodes:
        return None
    evidence = _evidence_count_from_rows(episodes, key)
    operator_evidence = any(
        str(row.get("source", "")) == "operator" or str(row.get("trust", "")) == "operator" for row in episodes
    )
    existing_lesson = [row for row in rows if row["kind"] == "lesson"]
    existing_workflow = [row for row in rows if row["kind"] == "workflow"]
    if operator_evidence or len(evidence) >= MIN_LESSON_EVIDENCE:
        created_lesson = False
        if not existing_lesson:
            content = str(episodes[-1].get("content", "") or "").strip()
            if not content:
                return None
            source = "operator" if operator_evidence else "steward"
            trust = "operator" if operator_evidence else "internal_verified"
            refs = " ".join([key, f"evidence:{len(evidence)}", *evidence])
            try:
                kid = _write(led, content, kind="lesson", key=key, refs=refs, source=source, trust=trust, now=now)
            except ValueError:
                return None
            _audit(
                led,
                "experience_promoted",
                f"knowledge:{kid}",
                {"to": "lesson", "key": key, "evidence": len(evidence), "from_episodes": [int(e["id"]) for e in episodes]},
            )
            existing_lesson = [led.rows("SELECT * FROM knowledge WHERE id = ?", (kid,))[0]]
            created_lesson = True
        if not existing_workflow and len(evidence) >= MIN_WORKFLOW_EVIDENCE:
            content = str(episodes[-1].get("content", "") or "").strip()
            if content:
                source = "operator" if operator_evidence else "steward"
                trust = "operator" if operator_evidence else "internal_verified"
                refs = " ".join([key, f"evidence:{len(evidence)}", *evidence])
                try:
                    kid = _write(led, content, kind="workflow", key=key, refs=refs, source=source, trust=trust, now=now)
                except ValueError:
                    kid = 0
                if kid:
                    _audit(
                        led,
                        "experience_promoted",
                        f"knowledge:{kid}",
                        {"to": "workflow", "key": key, "evidence": len(evidence)},
                    )
                    return {"promoted": True, "to": "workflow", "knowledge_id": kid, "evidence_count": len(evidence)}
        return {
            "promoted": created_lesson,
            "to": "lesson",
            "knowledge_id": int(existing_lesson[0]["id"]),
            "evidence_count": len(evidence),
        }
    return {"promoted": False, "to": "episode", "evidence_count": len(evidence)}


def record_episode(
    led: Any,
    content: str,
    *,
    key: str = "",
    evidence_id: str = "",
    source: str = "steward",
    now: datetime | float | None = None,
) -> dict[str, Any]:
    """Record one failure/recovery trace; may auto-promote to lesson/workflow by evidence count."""
    if not runtime_settings.get_bool(led, "experience.enabled", True):
        return {"created": False, "kind": "episode", "reason": "disabled", "promoted": False}
    key_token = str(key or "").strip()
    evidence_token = str(evidence_id or "").strip()
    if internal_tasks.is_internal(key_token) or internal_tasks.is_internal(evidence_token):
        return {"created": False, "kind": "episode", "reason": "internal_prefix", "promoted": False}
    refs = " ".join(token for token in [key_token, evidence_token] if token)
    trust = "operator" if source == "operator" else "internal_verified"
    try:
        kid = _write(led, content, kind="episode", key=key_token, refs=refs, source=source, trust=trust, now=now)
    except ValueError as exc:
        return {"created": False, "kind": "episode", "reason": f"rejected:{exc}", "promoted": False}
    promotion = _promote_key(led, key_token, now=now) if key_token else None
    return {
        "created": True,
        "kind": "episode",
        "knowledge_id": kid,
        "promoted": bool(promotion and promotion.get("promoted")),
        "promotion": promotion or {},
    }


def promote_pending(led: Any, *, now: datetime | float | None = None) -> list[dict[str, Any]]:
    """Scan episode groups by key and promote those that meet evidence thresholds."""
    if not runtime_settings.get_bool(led, "experience.enabled", True):
        return []
    rows = led.rows(
        "SELECT * FROM knowledge WHERE kind = 'episode' AND workspace_id = ? ORDER BY id",
        (workspace.current_id(),),
    )
    keys: list[str] = []
    for row in rows:
        tokens = refs_tokens(row.get("refs"))
        if tokens and tokens[0] not in keys:
            keys.append(tokens[0])
    results: list[dict[str, Any]] = []
    for key in keys:
        promotion = _promote_key(led, key, now=now)
        if promotion and promotion.get("promoted"):
            results.append({"key": key, **promotion})
    return results


def annotate_rows(led: Any, rows: list[dict[str, Any]], *, now: datetime | float | None = None) -> list[dict[str, Any]]:
    open_conflicts = list_conflicts(led, unresolved_only=True)
    counts: dict[int, int] = {}
    for conflict in open_conflicts:
        for column in ("old_id", "new_id"):
            kid = int(conflict.get(column) or 0)
            if kid:
                counts[kid] = counts.get(kid, 0) + 1
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        info = annotate(item, now, conflict_open=counts.get(int(item.get("id") or 0), 0))
        item.update(info)
        out.append(item)
    return out


def summarize_conflicts(led: Any) -> str:
    return json.dumps({"open": len(list_conflicts(led, unresolved_only=True))}, ensure_ascii=False)
