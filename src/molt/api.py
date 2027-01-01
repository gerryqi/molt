"""Read-only JSON API payload builders for the console (``/api/v1/*``).

Every function takes :class:`Settings`, opens its own short-lived Ledger connection and returns a dict with
``schema_version``. Missing entities raise :class:`NotFound` (mapped to HTTP 404 by the dashboard).
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import doctor, experience, features, sandbox, seed
from .config import Settings
from .ledger import Ledger
from .summary import API_SCHEMA_VERSION, HEARTBEAT_MAX_AGE, PRODUCT_VERSION, ROLES

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
DEFAULT_EVENTS_LIMIT = 40
MAX_TEXT_CHARS = 200_000
MAX_ARTIFACT_CHARS = 400_000
MAX_EVENT_DETAILS = 4000
MAX_INSTRUCTIONS_CHARS = 20_000
MAX_RESULT_CHARS = 4000


class NotFound(LookupError):
    """Requested entity does not exist (maps to HTTP 404)."""


def _limit(value: int | None, default: int = DEFAULT_LIMIT, maximum: int = MAX_LIMIT) -> int:
    if value is None:
        return default
    try:
        return max(1, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _offset(value: int | None) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _envelope(**kwargs: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"schema_version": API_SCHEMA_VERSION}
    payload.update(kwargs)
    return payload


def _iso_from_mtime(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).astimezone().replace(microsecond=0).isoformat()
    except (OSError, OverflowError, ValueError):
        return ""


def _read_text_within(root: Path, raw_path: str, *, max_chars: int) -> tuple[str, bool, int]:
    """Read a text file only when it resolves inside ``root``; returns (text, truncated, bytes)."""
    root_resolved = root.resolve()
    path = Path(raw_path)
    resolved = (path if path.is_absolute() else root_resolved / path).resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise NotFound(f"path outside allowed root: {raw_path}")
    if not resolved.is_file():
        raise NotFound(f"file not found: {raw_path}")
    data = resolved.read_bytes()
    text = data.decode("utf-8", errors="replace")
    return text[:max_chars], len(text) > max_chars, len(data)


def _event_item(row: dict[str, Any], *, details_limit: int = MAX_EVENT_DETAILS) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "ts": row["ts"],
        "actor": row["actor"],
        "action": row["action"],
        "entity": row["entity"],
        "details": (row.get("details_json") or "")[:details_limit],
    }



GATE_ACTIONS = ("proof_gate", "web_gate", "second_opinion", "web_gate_error")


def _gate_item(row: dict[str, Any]) -> dict[str, Any]:
    try:
        details = json.loads(row.get("details_json") or "{}")
    except ValueError:
        details = {}
    if not isinstance(details, dict):
        details = {}
    action = str(row.get("action") or "")
    ok: bool | None
    summary = ""
    if action == "second_opinion":
        ok = bool(details.get("satisfied")) if details.get("available") else None
        summary = str(details.get("summary") or "")
    elif action == "web_gate_error":
        ok = False
        summary = str(details.get("error") or "")
    else:
        ok = bool(details.get("ok")) if not details.get("skipped") else None
        summary = str(details.get("reason") or details.get("skipped") or "")
    return {
        "ts": str(row.get("ts") or ""),
        "action": action,
        "ok": ok,
        "summary": summary[:300],
        "details": details,
    }


def _gate_items(led: Ledger, task_id: int, *, limit: int = 20) -> list[dict[str, Any]]:
    placeholders = ", ".join("?" for _ in GATE_ACTIONS)
    rows = led.rows(
        f"SELECT * FROM events WHERE entity = ? AND action IN ({placeholders}) ORDER BY id DESC LIMIT ?",
        (f"task:{task_id}", *GATE_ACTIONS, limit),
    )
    return [_gate_item(row) for row in rows]


def _events_for_entity(led: Ledger, entity: str, *, limit: int = 40) -> list[dict[str, Any]]:
    rows = led.rows(
        "SELECT * FROM events WHERE entity = ? OR entity LIKE ? ORDER BY id DESC LIMIT ?",
        (entity, f"{entity}:%", limit),
    )
    return [_event_item(row) for row in rows]


# --- requirements -----------------------------------------------------------------


def list_requirements(
    settings: Settings,
    *,
    status: str | None = None,
    priority: str | None = None,
    node: str | None = None,
    source: str | None = None,
    q: str | None = None,
    workspace: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    lim, off = _limit(limit), _offset(offset)
    where: list[str] = []
    params: list[Any] = []
    for column, value in (("status", status), ("priority", priority), ("node_id", node), ("source", source),
                          ("workspace_id", workspace)):
        if value:
            where.append(f"{column} = ?")
            params.append(value)
    if q:
        where.append("(req_id LIKE ? OR title LIKE ? OR motivation LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like])
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    led = Ledger(settings.ledger_path)
    try:
        total = int(led.rows(f"SELECT COUNT(*) AS n FROM requirements{clause}", tuple(params))[0]["n"] or 0)
        rows = led.rows(
            "SELECT id, req_id, title, status, priority, source, source_url, node_id, created_at, updated_at,"
            " acceptance_json, change_points_json FROM requirements"
            f"{clause} ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, lim, off),
        )
        statuses = [
            {"status": row["status"], "count": int(row["n"])}
            for row in led.rows(
                "SELECT status, COUNT(*) AS n FROM requirements"
                + (" WHERE workspace_id = ?" if workspace else "")
                + " GROUP BY status ORDER BY n DESC",
                (workspace,) if workspace else (),
            )
        ]
    finally:
        led.close()
    items = [
        {
            "id": row["id"],
            "req_id": row["req_id"],
            "title": row["title"],
            "status": row["status"],
            "priority": row["priority"],
            "source": row["source"],
            "source_url": row["source_url"],
            "node_id": row["node_id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "acceptance_count": len(json.loads(row.get("acceptance_json") or "[]")),
            "change_points_count": len(json.loads(row.get("change_points_json") or "[]")),
        }
        for row in rows
    ]
    return _envelope(total=total, limit=lim, offset=off, statuses=statuses, items=items)


def get_requirement(settings: Settings, req_id: str) -> dict[str, Any]:
    led = Ledger(settings.ledger_path)
    try:
        rows = led.rows("SELECT * FROM requirements WHERE req_id = ?", (req_id,))
        if not rows:
            raise NotFound(f"unknown requirement: {req_id}")
        row = rows[0]
        tasks = [
            {
                "id": task["id"],
                "title": task["title"],
                "status": task["status"],
                "assignee": task["assignee"],
                "attempts": task["attempts"],
                "branch": task["branch"],
                "failure_class": task.get("failure_class", ""),
                "updated_at": task["updated_at"],
            }
            for task in led.rows("SELECT * FROM tasks WHERE requirement_id = ? ORDER BY id DESC", (row["id"],))
        ]
        events = _events_for_entity(led, f"requirement:{req_id}", limit=30)
    finally:
        led.close()
    markdown, truncated, md_bytes = "", False, 0
    if row.get("md_path"):
        try:
            markdown, truncated, md_bytes = _read_text_within(
                Path(settings.repo_root), row["md_path"], max_chars=MAX_TEXT_CHARS
            )
        except NotFound:
            markdown, truncated, md_bytes = "", False, 0
    requirement = {
        "id": row["id"],
        "req_id": row["req_id"],
        "title": row["title"],
        "status": row["status"],
        "priority": row["priority"],
        "source": row["source"],
        "source_url": row["source_url"],
        "node_id": row["node_id"],
        "md_path": row["md_path"],
        "motivation": row["motivation"],
        "acceptance": json.loads(row.get("acceptance_json") or "[]"),
        "change_points": json.loads(row.get("change_points_json") or "[]"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    return _envelope(
        requirement=requirement,
        markdown=markdown,
        markdown_truncated=truncated,
        markdown_bytes=md_bytes,
        tasks=tasks,
        events=events,
    )


# --- tasks ------------------------------------------------------------------------


def list_tasks(
    settings: Settings,
    *,
    status: str | None = None,
    req_id: str | None = None,
    role: str | None = None,
    workspace: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    lim, off = _limit(limit), _offset(offset)
    where: list[str] = []
    params: list[Any] = []
    if workspace:
        where.append("t.workspace_id = ?")
        params.append(workspace)
    if status:
        where.append("t.status = ?")
        params.append(status)
    if req_id:
        where.append("r.req_id = ?")
        params.append(req_id)
    if role:
        where.append("t.assignee LIKE ?")
        params.append(f"{str(role).strip().lower()[:16]}-%")
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    led = Ledger(settings.ledger_path)
    try:
        total = int(
            led.rows(
                f"SELECT COUNT(*) AS n FROM tasks t JOIN requirements r ON r.id = t.requirement_id{clause}",
                tuple(params),
            )[0]["n"]
            or 0
        )
        rows = led.rows(
            "SELECT t.id, t.requirement_id, r.req_id AS req_id, r.title AS req_title, t.title, t.status, t.assignee,"
            " t.attempts, t.branch, t.failure_class, t.result_summary, t.verdict, t.created_at, t.updated_at,"
            " (SELECT COUNT(*) FROM artifacts a WHERE a.task_id = t.id) AS artifact_count"
            f" FROM tasks t JOIN requirements r ON r.id = t.requirement_id{clause} ORDER BY t.id DESC LIMIT ? OFFSET ?",
            (*params, lim, off),
        )
        statuses = [
            {"status": row["status"], "count": int(row["n"])}
            for row in led.rows(
                "SELECT status, COUNT(*) AS n FROM tasks"
                + (" WHERE workspace_id = ?" if workspace else "")
                + " GROUP BY status ORDER BY n DESC",
                (workspace,) if workspace else (),
            )
        ]
    finally:
        led.close()
    items = [
        {
            "id": row["id"],
            "requirement_id": row["requirement_id"],
            "req_id": row["req_id"],
            "req_title": row["req_title"],
            "title": row["title"],
            "status": row["status"],
            "assignee": row["assignee"],
            "attempts": row["attempts"],
            "branch": row["branch"],
            "failure_class": row["failure_class"],
            "result_summary": (row["result_summary"] or "")[:300],
            "verdict": (row["verdict"] or "")[:200],
            "artifact_count": int(row["artifact_count"] or 0),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]
    return _envelope(total=total, limit=lim, offset=off, statuses=statuses, items=items)


def get_task(settings: Settings, task_id: int) -> dict[str, Any]:
    led = Ledger(settings.ledger_path)
    try:
        rows = led.rows("SELECT * FROM tasks WHERE id = ?", (task_id,))
        if not rows:
            raise NotFound(f"unknown task: {task_id}")
        task = rows[0]
        req_rows = led.rows("SELECT req_id, title, status FROM requirements WHERE id = ?", (task["requirement_id"],))
        artifacts = [
            {
                "id": item["id"],
                "kind": item["kind"],
                "name": Path(item["path"]).name,
                "path": item["path"],
                "sha256": item["sha256"],
                "summary": item["summary"],
                "created_at": item["created_at"],
                "exists": Path(item["path"]).is_file(),
            }
            for item in led.artifacts_for_task(task_id)
        ]
        events = _events_for_entity(led, f"task:{task_id}", limit=40)
        gates = _gate_items(led, task_id)
    finally:
        led.close()
    task_view = {
        key: task.get(key, "")
        for key in (
            "id",
            "requirement_id",
            "title",
            "status",
            "assignee",
            "attempts",
            "branch",
            "worktree",
            "artifact_path",
            "verdict",
            "failure_class",
            "lease_expires_at",
            "created_at",
            "updated_at",
        )
    }
    task_view["instructions"] = (task.get("instructions") or "")[:MAX_INSTRUCTIONS_CHARS]
    task_view["result_summary"] = (task.get("result_summary") or "")[:MAX_RESULT_CHARS]
    requirement = req_rows[0] if req_rows else {"req_id": "", "title": "", "status": ""}
    return _envelope(task=task_view, requirement=requirement, artifacts=artifacts, events=events, gates=gates)


def read_artifact(settings: Settings, task_id: int, name: str) -> dict[str, Any]:
    safe_name = Path(name).name
    if not safe_name or safe_name != name or safe_name in (".", ".."):
        raise NotFound(f"invalid artifact name: {name}")
    led = Ledger(settings.ledger_path)
    try:
        matches = [item for item in led.artifacts_for_task(task_id) if Path(item["path"]).name == safe_name]
    finally:
        led.close()
    if not matches:
        raise NotFound(f"unknown artifact: {name}")
    entry = matches[-1]
    root = Path(settings.state_dir) / "artifacts"
    content, truncated, size = _read_text_within(root, entry["path"], max_chars=MAX_ARTIFACT_CHARS)
    return _envelope(
        task_id=task_id,
        name=safe_name,
        kind=entry["kind"],
        path=entry["path"],
        sha256=entry["sha256"],
        content=content,
        truncated=truncated,
        bytes=size,
    )


# --- events -----------------------------------------------------------------------


def list_events(
    settings: Settings,
    *,
    actor: str | None = None,
    action: str | None = None,
    entity: str | None = None,
    workspace: str | None = None,
    before_id: int | None = None,
    after_id: int | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    lim = _limit(limit, default=DEFAULT_EVENTS_LIMIT)
    where: list[str] = []
    params: list[Any] = []
    if actor:
        where.append("actor = ?")
        params.append(actor)
    if action:
        where.append("action = ?")
        params.append(action)
    if entity:
        where.append("entity LIKE ?")
        params.append(f"{entity}%")
    if workspace:
        where.append("workspace_id = ?")
        params.append(workspace)
    if after_id is not None:
        where.append("id > ?")
        params.append(int(after_id))
    elif before_id is not None:
        where.append("id < ?")
        params.append(int(before_id))
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    ws_clause = " WHERE workspace_id = ?" if workspace else ""
    ws_params: tuple[Any, ...] = (workspace,) if workspace else ()
    led = Ledger(settings.ledger_path)
    try:
        latest_id = int(led.rows("SELECT COALESCE(MAX(id), 0) AS n FROM events")[0]["n"] or 0)
        rows = led.rows(f"SELECT * FROM events{clause} ORDER BY id DESC LIMIT ?", (*params, lim + 1))
        actors = [
            {"actor": row["actor"], "count": int(row["n"])}
            for row in led.rows(
                "SELECT actor, COUNT(*) AS n FROM events" + ws_clause + " GROUP BY actor ORDER BY n DESC",
                ws_params,
            )
        ]
    finally:
        led.close()
    has_more = len(rows) > lim
    rows = rows[:lim]
    items = [_event_item(row) for row in rows]
    next_before_id = items[-1]["id"] if (has_more and after_id is None and items) else None
    return _envelope(
        latest_id=latest_id,
        has_more=has_more,
        next_before_id=next_before_id,
        actors=actors,
        items=items,
    )


# --- roles ------------------------------------------------------------------------

ROLE_LOG_MAX_BYTES = 256_000


def get_role_detail(settings: Settings, name: str, workspace: str | None = None) -> dict[str, Any]:
    """Header/overview bundle for one loop role (scout/steward/artisan), scoped to a workspace."""
    role = str(name or "").strip().lower()
    if role not in ROLES:
        raise NotFound(f"unknown role: {role[:32]}")
    ws = str(workspace or "self")
    ws_clause = " AND workspace_id = ?"
    ws_arg: tuple[Any, ...] = (ws,)
    led = Ledger(settings.ledger_path)
    try:
        beat = sandbox.read_heartbeat(led, role, workspace_id=ws)
        activity = sandbox.read_activity(led, role, workspace_id=ws)
        try:
            restarts = int(led.get_meta(f"{role}_restarts", "0") or 0) if ws == "self" else 0
        except ValueError:
            restarts = 0
        extras: dict[str, Any] = {
            "halted": led.get_meta("molt_halted", "") == "1",
            "halt_reason": led.get_meta("molt_halt_reason", ""),
        }
        if role == "scout":
            suffix = "" if ws == "self" else f".{ws}"
            try:
                extras["idle_streak"] = int(led.get_meta(f"scout_idle_streak{suffix}", "0") or 0)
            except ValueError:
                extras["idle_streak"] = 0
            extras["last_fresh_ts"] = led.get_meta(f"scout_last_fresh_ts{suffix}", "")
        active_tasks = led.rows(
            "SELECT t.id, r.req_id, r.title AS req_title, t.title, t.status, t.assignee, t.updated_at"
            " FROM tasks t JOIN requirements r ON r.id = t.requirement_id"
            " WHERE t.assignee LIKE ? AND t.status IN ('queued','leased','done')"
            " AND t.workspace_id = ?"
            " ORDER BY t.id DESC LIMIT 10",
            (f"{role}-%", *ws_arg),
        )
        last_event = led.rows(
            "SELECT id, ts, actor, action, entity, details_json FROM events"
            f" WHERE actor = ?{ws_clause} ORDER BY id DESC LIMIT 1",
            (role, *ws_arg),
        )
        llm_today = led.rows(
            "SELECT COUNT(*) AS calls, COALESCE(SUM(tokens), 0) AS tokens FROM llm_trace"
            f" WHERE role = ? AND ts >= ?{ws_clause}",
            (role, datetime.now(timezone.utc).date().isoformat(), *ws_arg),
        )
    finally:
        led.close()
    age = round(time.time() - beat[1], 1) if beat else None
    return _envelope(
        role=role,
        pid=beat[0] if beat else None,
        online=age is not None and age <= HEARTBEAT_MAX_AGE[role],
        heartbeat_age=age,
        heartbeat_threshold=HEARTBEAT_MAX_AGE[role],
        activity=activity,
        restarts=restarts,
        extras=extras,
        active_tasks=active_tasks,
        last_event=dict(last_event[0]) if last_event else None,
        llm_today=dict(llm_today[0]) if llm_today else {"calls": 0, "tokens": 0},
    )


def get_role_log(
    settings: Settings, name: str, lines: int | None = None, workspace: str | None = None
) -> dict[str, Any]:
    """Tail of ``state/logs/<role>.log`` (or ``state/logs/<ws>/nova.log`` for an instance)."""
    role = str(name or "").strip().lower()
    if role not in ROLES:
        raise NotFound(f"unknown role: {role[:32]}")
    count = max(1, min(int(lines or 200), 1000))
    ws = str(workspace or "self")
    if ws == "self":
        path = Path(settings.repo_root) / "state" / "logs" / f"{role}.log"
    else:
        path = Path(settings.state_dir) / "logs" / ws / "nova.log"
    if not path.is_file():
        return _envelope(role=role, size=0, text="", shown=0, truncated=False)
    size = path.stat().st_size
    with path.open("rb") as fh:
        head_cut = False
        if size > ROLE_LOG_MAX_BYTES:
            fh.seek(-ROLE_LOG_MAX_BYTES, os.SEEK_END)
            fh.readline()  # drop the possibly partial first line
            head_cut = True
        chunk = fh.read()
    all_lines = chunk.decode("utf-8", errors="replace").splitlines()
    keep = all_lines[-count:]
    return _envelope(
        role=role,
        size=size,
        text="\n".join(keep),
        shown=len(keep),
        truncated=head_cut or len(all_lines) > len(keep),
    )


def _trace_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "ts": row["ts"],
        "kind": "llm",
        "role": row["role"],
        "task_id": row["task_id"],
        "entity": None,
        "purpose": row["purpose"],
        "model": row["model"],
        "tokens": int(row["tokens"] or 0),
        "elapsed_s": float(row["elapsed_s"] or 0),
        "ok": bool(row["ok"]),
        "error": row["error"],
        "in_chars": int(row["in_chars"] or 0),
        "out_chars": int(row["out_chars"] or 0),
        "preview_in": row["preview_in"],
        "preview_out": row["preview_out"],
    }


def _system_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    for row in rows:
        entity = row["entity"] or ""
        linked_task = None
        if entity.startswith("task:") and entity[5:].isdigit():
            linked_task = int(entity[5:])
        items.append(
            {
                "id": -int(row["id"]),
                "ts": row["ts"],
                "kind": "system",
                "role": row["actor"],
                "task_id": linked_task,
                "entity": row["entity"],
                "purpose": row["action"],
                "model": "",
                "tokens": 0,
                "elapsed_s": 0.0,
                "ok": "reject" not in row["action"] and "fail" not in row["action"],
                "error": "",
                "in_chars": 0,
                "out_chars": 0,
                "preview_in": "",
                "preview_out": (row.get("details_json") or "")[:400],
            }
        )
    return items


TRACE_SYSTEM_ACTIONS = (
    "cycle_done",
    "requirement_created",
    "task_created",
    "task_done",
    "task_failed",
    "task_rejected",
    "task_merged",
    "deploy_requested",
    "deploy_ok",
)


def get_role_trace(
    settings: Settings,
    name: str,
    limit: int | None = None,
    task_id: int | None = None,
    workspace: str | None = None,
) -> dict[str, Any]:
    """Merge per-role LLM call traces with system events, newest first.

    ``task_id`` restricts the view to one task: LLM rows of that task plus audit rows
    whose entity is that task; the ``tasks`` facet always lists every traceable task.
    """
    role = str(name or "").strip().lower()
    if role not in ROLES:
        raise NotFound(f"unknown role: {role[:32]}")
    lim = _limit(limit, default=60, maximum=200)
    wanted = int(task_id) if task_id else None
    ws = str(workspace or "self")
    ws_clause = " AND workspace_id = ?"
    ws_arg: tuple[Any, ...] = (ws,)
    led = Ledger(settings.ledger_path)
    try:
        traces = [
            _trace_item(row)
            for row in led.recent_llm_traces(role=role, task_id=wanted, limit=lim, workspace_id=ws)
        ]
        marks = ",".join("?" for _ in TRACE_SYSTEM_ACTIONS)
        if wanted is not None:
            entity_clause = " AND entity = ?"
            params: tuple[Any, ...] = (role, *TRACE_SYSTEM_ACTIONS, f"task:{wanted}", *ws_arg, lim)
        else:
            entity_clause = ""
            params = (role, *TRACE_SYSTEM_ACTIONS, *ws_arg, lim)
        systems = _system_items(
            led.rows(
                f"SELECT id, ts, actor, action, entity, details_json FROM events"  # noqa: S608
                f" WHERE actor = ? AND action IN ({marks}){entity_clause}{ws_clause}"
                " ORDER BY id DESC LIMIT ?",
                params,
            )
        )
        facet = led.rows(
            "SELECT task_id AS id, COUNT(*) AS calls FROM llm_trace"
            f" WHERE role = ? AND task_id IS NOT NULL{ws_clause}"
            " GROUP BY task_id ORDER BY MAX(id) DESC LIMIT 30",
            (role, *ws_arg),
        )
    finally:
        led.close()
    merged = sorted([*traces, *systems], key=lambda item: item["ts"], reverse=True)[: lim * 2]
    return _envelope(role=role, items=merged, tasks=[dict(row) for row in facet])


def get_task_trace(settings: Settings, task_id: int) -> dict[str, Any]:
    """Execution process for one task: LLM calls plus the task's own audit events."""
    detail = get_task(settings, int(task_id))
    led = Ledger(settings.ledger_path)
    try:
        traces = [_trace_item(row) for row in led.recent_llm_traces(task_id=int(task_id), limit=100)]
        systems = _system_items(
            led.rows(
                "SELECT id, ts, actor, action, entity, details_json FROM events"
                " WHERE entity IN (?, ?) ORDER BY id DESC LIMIT 40",
                (f"task:{int(task_id)}", f"artifact:{int(task_id)}"),
            )
        )
    finally:
        led.close()
    merged = sorted([*traces, *systems], key=lambda item: item["ts"], reverse=True)
    return _envelope(
        task_id=int(task_id),
        task=detail["task"],
        requirement=detail["requirement"],
        items=merged,
    )


# --- features / seed / versions / knowledge / sources -----------------------------


def get_features(settings: Settings, *, workspace: str | None = None) -> dict[str, Any]:
    from . import workspace as _workspace

    ws = str(workspace or _workspace.current_id())
    led = Ledger(settings.ledger_path)
    try:
        nodes = features.sync(led, settings.repo_root, workspace_id=ws)
        ordered = features.ordered_tree(nodes)
        req_rows = led.rows(
            "SELECT req_id, node_id FROM requirements WHERE node_id != '' AND workspace_id = ? ORDER BY id DESC",
            (ws,),
        )
    finally:
        led.close()
    node_reqs: dict[str, list[str]] = {}
    for row in req_rows:
        node_reqs.setdefault(row["node_id"], []).append(row["req_id"])
    items = [
        {
            "id": node["id"],
            "parent": node.get("parent", ""),
            "title": node["title"],
            "status": node["status"],
            "deps": node.get("deps", []),
            "acceptance": node.get("acceptance", []),
            "depth": node.get("depth", 0),
            "requirements": node_reqs.get(node["id"], []),
        }
        for node in ordered
    ]
    return _envelope(items=items)


def get_seed(settings: Settings, *, workspace: str | None = None) -> dict[str, Any]:
    led = Ledger(settings.ledger_path)
    try:
        info = seed.load_seed(settings.repo_root)
        info = seed.scope_info(info, workspace)
        version = seed.ensure_seed_version(led, info, workspace_id=workspace) if info.get("present") else 0
        versions = [
            {
                "version": item["version"],
                "sha256": item.get("sha256", ""),
                "path": item.get("path", ""),
                "mode": item.get("mode", ""),
                "workspace": item.get("workspace", ""),
                "created_at": item.get("created_at", ""),
            }
            for item in led.list_seed_versions(20, workspace_id=workspace)
        ]
    finally:
        led.close()
    return _envelope(
        present=bool(info.get("present")),
        version=version,
        sha256=(info.get("sha256") or "")[:16],
        mode=info.get("mode", ""),
        workspace=info.get("workspace", ""),
        updated=info.get("updated", ""),
        goal=info.get("goal", ""),
        content=str(info.get("content") or ""),
        success_criteria=info.get("success_criteria", []),
        red_lines=info.get("red_lines", []),
        versions=versions,
    )


def list_versions(settings: Settings, *, workspace: str | None = None) -> dict[str, Any]:
    """Version snapshots. Non-self workspaces have no anchor pointers, so meta stays blank."""
    ws = workspace or "self"
    led = Ledger(settings.ledger_path)
    try:
        meta = {
            key: (led.get_meta(key, "") if ws == "self" else "")
            for key in ("active_version", "previous_version", "pending_version", "deploy_failed")
        }
        released: dict[str, str] = {}
        ws_clause = "" if ws == "self" else " AND workspace_id = ?"
        for row in led.rows(
            f"SELECT entity, MAX(ts) AS ts FROM events WHERE action = 'deploy_ok'{ws_clause} GROUP BY entity",
            () if ws == "self" else (ws,),
        ):
            entity = str(row["entity"] or "")
            name = entity[len("version:") :] if entity.startswith("version:") else entity
            if name:
                released[name] = str(row["ts"] or "")
    finally:
        led.close()
    root = sandbox.versions_root(settings.repo_root)
    items: list[dict[str, Any]] = []
    if root.is_dir():
        for entry in root.iterdir():
            if not entry.is_dir():
                continue
            size = sum(item.stat().st_size for item in entry.rglob("*") if item.is_file())
            items.append(
                {
                    "name": entry.name,
                    "created_at": _iso_from_mtime(entry),
                    "released_at": released.get(entry.name, ""),
                    "has_src": (entry / "src" / "molt").is_dir(),
                    "bytes": size,
                    "active": entry.name == meta["active_version"],
                    "previous": entry.name == meta["previous_version"],
                    "pending": entry.name == meta["pending_version"],
                    "deploy_failed": entry.name == meta["deploy_failed"],
                }
            )
    items.sort(key=lambda item: (item["created_at"], item["name"]), reverse=True)
    git_commits: list[dict[str, str]] = []
    git_tags: list[dict[str, str]] = []
    if ws != "self":
        root = Path(settings.repo_root)
        try:
            log_proc = sandbox.git(root, "log", "-n", "30", "--date=iso-strict", "--pretty=format:%h|%ad|%s")
            for line in (log_proc.stdout or "").splitlines():
                parts = line.split("|", 2)
                if len(parts) == 3:
                    git_commits.append({"hash": parts[0].strip(), "date": parts[1].strip(), "subject": parts[2].strip()})
        except Exception:
            git_commits = []
        try:
            tag_proc = sandbox.git(
                root, "tag", "--list", "--sort=-creatordate", "--format=%(refname:short)|%(creatordate:iso8601)"
            )
            for line in (tag_proc.stdout or "").splitlines():
                if "|" in line:
                    name, when = line.split("|", 1)
                    git_tags.append({"name": name.strip(), "created_at": when.strip()})
        except Exception:
            git_tags = []
    return _envelope(meta=meta, items=items, git_commits=git_commits, git_tags=git_tags)


_CHANGELOG_H2_RE = re.compile(r"^##\s+\[([^\]]+)\]")


def _changelog_sections(text: str) -> dict[str, str]:
    """Split a Keep-a-Changelog markdown file into ``{section key: body}`` entries."""
    sections: dict[str, str] = {}
    key: str | None = None
    body: list[str] = []
    for line in text.splitlines():
        match = _CHANGELOG_H2_RE.match(line)
        if match:
            if key is not None:
                sections.setdefault(key.strip().lower(), "\n".join(body).strip())
            key = match.group(1)
            body = []
        elif key is not None:
            body.append(line)
    if key is not None:
        sections.setdefault(key.strip().lower(), "\n".join(body).strip())
    return sections


def _deploy_notes(settings: Settings, name: str) -> tuple[str, str] | None:
    """Build a changelog-style section from ledger deploy events for a deployment tag."""
    led = Ledger(settings.ledger_path)
    try:
        rows = led.rows(
            "SELECT action, ts, details_json FROM events WHERE entity = ? AND action IN ('deploy_requested','deploy_ok') ORDER BY id DESC",
            (f"version:{name}",),
        )
        if not rows:
            return None
        details: dict[str, Any] = {}
        deployed_at = ""
        for row in rows:
            try:
                payload = json.loads(row["details_json"] or "{}")
            except ValueError:
                payload = {}
            if row["action"] == "deploy_ok":
                deployed_at = deployed_at or str(row["ts"] or "")
                details = {**payload, **details}
            elif row["action"] == "deploy_requested":
                for key, value in payload.items():
                    details.setdefault(key, value)
        req_id = str(details.get("req_id") or "")
        req: dict[str, Any] | None = None
        if req_id and not req_id.startswith("v-"):
            found = led.rows("SELECT * FROM requirements WHERE req_id = ?", (req_id,))
            req = dict(found[0]) if found else None
    except Exception:
        return None
    finally:
        try:
            led.close()
        except Exception:
            pass
    feature = str(details.get("feature") or "") or (str(req["title"]) if req else "")
    if not feature and not req:
        return None
    lines: list[str] = [f"### {feature or name}", ""]
    facts: list[str] = []
    if req_id:
        facts.append(f"- 需求：{req_id}")
    commit = str(details.get("commit") or "")
    if commit:
        facts.append(f"- 提交：{commit[:12]}")
    if deployed_at:
        facts.append(f"- 部署时间：{deployed_at}")
    if not facts:
        facts.append("- 来源：账本部署记录")
    lines.extend(facts)
    if req:
        motivation = str(req.get("motivation") or "").strip()
        if motivation:
            lines += ["", "### 需求动机", "", motivation]
        acceptance = json.loads(req.get("acceptance_json") or "[]")
        if acceptance:
            lines += ["", "### 验收标准", ""]
            lines.extend(f"- {item}" for item in acceptance[:4])
    return feature or name, "\n".join(lines).strip()


def get_version_changelog(settings: Settings, version: str) -> dict[str, Any]:
    """Return the CHANGELOG.zh-CN.md section that documents ``version`` (tag ``v1.2.0`` -> ``1.2.0``).

    Deployment tags without a CHANGELOG section fall back to the ledger deploy events
    (feature title, requirement card motivation and acceptance).
    """
    raw = str(version or "").strip()[:80]
    keys = [raw]
    if raw.startswith("v"):
        keys.append(raw[1:])
    path = Path(settings.repo_root) / "CHANGELOG.zh-CN.md"
    sections: dict[str, str] = {}
    if path.is_file():
        try:
            sections = _changelog_sections(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            sections = {}
    for key in keys:
        body = sections.get(key.lower())
        if body is not None:
            truncated = len(body) > MAX_TEXT_CHARS
            return _envelope(
                version=raw,
                title=key,
                found=True,
                source="changelog",
                markdown=body[:MAX_TEXT_CHARS],
                truncated=truncated,
            )
    notes = _deploy_notes(settings, raw)
    if notes is not None:
        title, body = notes
        truncated = len(body) > MAX_TEXT_CHARS
        return _envelope(
            version=raw,
            title=title,
            found=True,
            source="ledger",
            markdown=body[:MAX_TEXT_CHARS],
            truncated=truncated,
        )
    return _envelope(version=raw, title="", found=False, source="", markdown="", truncated=False)


def list_knowledge(
    settings: Settings,
    *,
    kind: str | None = None,
    workspace: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    lim, off = _limit(limit), _offset(offset)
    clauses: list[str] = []
    kparams: list[Any] = []
    if kind:
        clauses.append("kind = ?")
        kparams.append(kind)
    if workspace:
        clauses.append("workspace_id = ?")
        kparams.append(workspace)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params: tuple[Any, ...] = tuple(kparams)
    led = Ledger(settings.ledger_path)
    try:
        total = int(led.rows(f"SELECT COUNT(*) AS n FROM knowledge{where}", params)[0]["n"] or 0)
        rows = led.rows(
            f"SELECT id, kind, content, refs, trust, source, sha256, expires_at, created_at"
            f" FROM knowledge{where} ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, lim, off),
        )
        rows = experience.annotate_rows(led, rows)
        kinds = [
            {"kind": row["kind"], "count": int(row["n"])}
            for row in led.rows(
                "SELECT kind, COUNT(*) AS n FROM knowledge"
                + (" WHERE workspace_id = ?" if workspace else "")
                + " GROUP BY kind ORDER BY n DESC",
                (workspace,) if workspace else (),
            )
        ]
        conflicts_open = len(experience.list_conflicts(led, unresolved_only=True))
    finally:
        led.close()
    return _envelope(
        total=total,
        limit=lim,
        offset=off,
        kinds=kinds,
        conflicts_open=conflicts_open,
        items=rows,
    )


def get_ops(settings: Settings) -> dict[str, Any]:
    """Readiness report for the ops page (same check set as ``molt doctor`` and ``/api/ready``)."""
    checks = doctor.collect_checks(settings)
    report = doctor.ready(checks)
    return _envelope(
        ready=bool(report["ok"]),
        failed=list(report["failed"]),
        warnings=doctor.warnings(checks),
        product_version=PRODUCT_VERSION,
        checks=checks,
    )


def get_sources(settings: Settings, *, workspace: str | None = None) -> dict[str, Any]:
    from . import world as _world_mod
    from . import workspace as _ws_mod

    wid = str(workspace or _ws_mod.current_id())
    led = Ledger(settings.ledger_path)
    try:
        seen_count = int(
            led.rows("SELECT COUNT(*) AS n FROM seen WHERE workspace_id = ?", (wid,))[0]["n"] or 0
        )
        cycle_rows = led.rows(
            "SELECT id, ts, actor, action, details_json FROM events"
            " WHERE action IN ('cycle_done', 'cycle_failed') AND workspace_id = ? ORDER BY id DESC LIMIT 6",
            (wid,),
        )
        injection_rows = led.rows(
            "SELECT id, ts, actor, entity, details_json FROM events"
            " WHERE action = 'injection_suspicious' AND workspace_id = ? ORDER BY id DESC LIMIT 10",
            (wid,),
        )
    finally:
        led.close()
    cycles: list[dict[str, Any]] = []
    latest_stats: dict[str, dict[str, Any]] = {}
    for row in cycle_rows:
        try:
            details = json.loads(row.get("details_json") or "{}")
        except ValueError:
            details = {}
        per_source = details.get("per_source") if isinstance(details.get("per_source"), dict) else {}
        cycles.append(
            {
                "id": int(row["id"]),
                "ts": row["ts"],
                "action": row["action"],
                "fetched": details.get("fetched"),
                "fresh": details.get("fresh"),
                "written": details.get("written"),
                "llm_called": details.get("llm_called"),
                "dropped_by_rules": details.get("dropped_by_rules"),
                "dropped_duplicates": details.get("dropped_duplicates"),
                "per_source": per_source,
                "error": str(details.get("error", ""))[:300],
            }
        )
        if row["action"] == "cycle_done" and not latest_stats and per_source:
            latest_stats = per_source
    cursor_path = _world_mod.scoped_state_path(Path(settings.state_dir), "world_cursors.json", wid)
    cursors: dict[str, str] = {}
    cursors_updated_at = ""
    if cursor_path.is_file():
        try:
            raw = json.loads(cursor_path.read_text(encoding="utf-8"))
            cursors = raw if isinstance(raw, dict) else {}
        except ValueError:
            cursors = {}
        cursors_updated_at = _iso_from_mtime(cursor_path)
    injection_events: list[dict[str, Any]] = []
    for row in injection_rows:
        try:
            details = json.loads(row.get("details_json") or "{}")
        except ValueError:
            details = {}
        if not isinstance(details, dict):
            details = {}
        raw_items_value = details.get("items")
        raw_items: list[Any] = raw_items_value if isinstance(raw_items_value, list) else []
        raw_patterns_value = details.get("patterns")
        raw_patterns: list[Any] = raw_patterns_value if isinstance(raw_patterns_value, list) else []
        injection_events.append(
            {
                "id": int(row["id"]),
                "ts": row["ts"],
                "actor": row["actor"],
                "entity": row["entity"],
                "count": int(details.get("count", 0) or 0),
                "items": [
                    {"idx": item.get("idx"), "source": str(item.get("source", ""))[:40]}
                    for item in raw_items[:20]
                    if isinstance(item, dict)
                ],
                "patterns": [str(pattern)[:60] for pattern in raw_patterns[:20]],
            }
        )
    names = sorted(set(latest_stats) | {"arxiv", "github"})
    sources = [
        {
            "name": name,
            "count": int((latest_stats.get(name) or {}).get("count", 0) or 0),
            "errors": int((latest_stats.get(name) or {}).get("errors", 0) or 0),
        }
        for name in names
    ]
    return _envelope(
        sources=sources,
        github_watchlist=list(getattr(settings, "github_watchlist", ()) or ()),
        arxiv_queries=list(getattr(settings, "arxiv_queries", ()) or ()),
        seen_count=seen_count,
        cursors=cursors,
        cursors_updated_at=cursors_updated_at,
        cycles=cycles,
        latest_cycle_ts=cycles[0]["ts"] if cycles else "",
        injection_scan_enabled=True,
        injection_events=injection_events,
    )
