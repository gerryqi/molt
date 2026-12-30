"""Write-side console actions (1.1.0): seed editing + steward review, steward chat, loop control,
version rollback requests and requirement-card maintenance.

All functions open their own Ledger connection and return plain JSON-ready dicts. Authentication and
role checks happen in the dashboard routes; every action writes an audit event with the username.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import auth, planner, runtime_settings, sandbox, seed, steward
from . import workspace as _ws_mod
from .config import Settings
from .ledger import Ledger, utcnow

MAX_SEED_CHARS = 20000
MIN_SEED_CHARS = 20
MAX_CHAT_CHARS = 2000
HALT_KEY = "molt_halted"
HALT_REASON_KEY = "molt_halt_reason"
HALT_SINCE_KEY = "molt_halt_since"


class ActionError(ValueError):
    """User-facing validation error (mapped to HTTP 400)."""


class _OfflineClient:
    """Client stub so steward.write_brief falls back to its deterministic brief without an LLM call."""

    def complete_json(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("offline")


def _sections(text: str) -> dict[str, str]:
    parsed = seed.parse_seed(text)
    return {
        "目标": str(parsed.get("goal", "")).strip(),
        "成功标准": "\n".join(parsed.get("success_criteria") or []),
        "红线": "\n".join(parsed.get("red_lines") or []),
        "首批功能点": "\n".join(parsed.get("initial_features") or []),
    }


def _changed_sections(old: str, new: str) -> list[str]:
    old_s, new_s = _sections(old), _sections(new)
    changed = [name for name in new_s if old_s.get(name, "") != new_s.get(name, "")]
    if not changed and old.strip() != new.strip():
        changed = ["其他内容"]
    return changed


def _unique_req_id(led: Ledger, suffix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    base = f"REQ-{stamp}-{suffix}"
    candidate = base
    idx = 2
    while led.rows("SELECT id FROM requirements WHERE req_id = ?", (candidate,)):
        candidate = f"{base}-{idx}"
        idx += 1
    return candidate


def _write_requirement(settings: Settings, req_id: str, draft: dict[str, Any]) -> Path:
    out_dir = Path(settings.requirements_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = planner.slugify(str(draft.get("title") or "seed-update"))
    path = out_dir / f"{req_id}-{slug}.md"
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path.write_text(planner.render_markdown(draft, req_id, created_at=created), encoding="utf-8")
    return path


def _open_task_count(led: Ledger, workspace_id: str | None = None) -> int:
    ws = workspace_id or _ws_mod.current_id()
    rows = led.rows(
        "SELECT COUNT(*) AS n FROM tasks WHERE status IN ('queued', 'leased', 'done') AND workspace_id = ?",
        (ws,),
    )
    return int(rows[0]["n"] or 0)


def _create_task(
    settings: Settings, led: Ledger, requirement: dict[str, Any], workspace_id: str | None = None
) -> int:
    return steward.create_task_for_requirement(
        settings,
        Path(settings.repo_root),
        led,
        requirement,
        _OfflineClient(),
        lambda _msg: None,
        workspace_id=workspace_id,
    )


def _review_seed(
    settings: Settings,
    led: Ledger,
    *,
    username: str,
    old_content: str,
    new_content: str,
    seed_version: int,
    seed_info: dict[str, Any],
    workspace_id: str | None = None,
) -> dict[str, Any]:
    changed = _changed_sections(old_content, new_content)
    goal = str(seed_info.get("goal", ""))
    criteria = [str(item) for item in (seed_info.get("success_criteria") or [])]
    high_priority = any(name in ("目标", "红线") for name in changed)
    existing_cards = [
        row
        for row in led.list_requirements(limit=200, workspace_id=workspace_id)
        if row.get("source") == "seed" and row.get("status") in ("proposed", "building")
    ]
    existing_cards.sort(key=lambda item: int(item["id"]), reverse=True)
    card: dict[str, Any] | None = None
    target: dict[str, Any] | None = None
    if existing_cards:
        row = existing_cards[0]
        draft = {
            "title": str(row["title"]),
            "source": "seed",
            "source_url": "",
            "priority": "high" if high_priority else str(row.get("priority") or "medium"),
            "motivation": (
                f"种子更新至 v{seed_version}（操作者 {username}；变更：{'、'.join(changed) or '无正文差异'}）。"
                f"目标：{goal[:500]}"
            ),
            "acceptance": criteria or ["更新后通过 ci 与 verify_release", "看板展示新种子版本"],
            "change_points": ["seed/SEED.md", "src/molt/planner.py", "src/molt/summary.py"],
            "node_id": str(row.get("node_id") or ""),
        }
        led.conn.execute(
            "UPDATE requirements SET title = ?, motivation = ?, acceptance_json = ?, change_points_json = ?, "
            "priority = ?, updated_at = ? WHERE id = ?",
            (
                draft["title"],
                draft["motivation"],
                json.dumps(draft["acceptance"], ensure_ascii=False),
                json.dumps(draft["change_points"], ensure_ascii=False),
                draft["priority"],
                utcnow(),
                int(row["id"]),
            ),
        )
        led.conn.commit()
        path = Path(str(row.get("md_path") or ""))
        if path.is_file():
            path.write_text(planner.render_markdown(draft, str(row["req_id"])), encoding="utf-8")
        led.audit(
            "steward",
            "requirement_updated",
            f"requirement:{row['req_id']}",
            {"seed_version": seed_version, "changed": changed, "by": username},
            workspace_id=workspace_id,
        )
        card = {"action": "updated", "req_id": str(row["req_id"]), "title": draft["title"], "status": str(row["status"])}
        target = led.rows("SELECT * FROM requirements WHERE id = ?", (int(row["id"]),))[0]
        target["acceptance"] = draft["acceptance"]
        target["change_points"] = draft["change_points"]
    elif changed:
        title = f"按种子 v{seed_version} 同步更新：{'、'.join(changed)}"[:120]
        req_id = _unique_req_id(led, "seed")
        draft = {
            "title": title,
            "source": "seed",
            "source_url": "",
            "priority": "high" if high_priority else "medium",
            "motivation": (
                f"种子于 {utcnow()} 更新至 v{seed_version}（操作者 {username}；变更：{'、'.join(changed)}）。"
                f"目标：{goal[:500]}"
            ),
            "acceptance": criteria or ["更新后通过 ci 与 verify_release", "看板展示新种子版本"],
            "change_points": ["seed/SEED.md", "src/molt/planner.py", "src/molt/summary.py"],
            "node_id": "",
        }
        path = _write_requirement(settings, req_id, draft)
        new_id = led.add_requirement(
            {
                "req_id": req_id,
                "title": title,
                "source": "seed",
                "source_url": "",
                "priority": draft["priority"],
                "status": "proposed",
                "md_path": str(path),
                "motivation": draft["motivation"],
                "acceptance": draft["acceptance"],
                "change_points": draft["change_points"],
                "node_id": "",
                **({"workspace_id": workspace_id} if workspace_id else {}),
            }
        )
        led.audit(
            "steward",
            "requirement_created",
            f"requirement:{req_id}",
            {"title": title, "source": "seed", "seed_version": seed_version, "changed": changed, "by": username},
            workspace_id=workspace_id,
        )
        card = {"action": "created", "req_id": req_id, "title": title, "status": "proposed"}
        target = led.rows("SELECT * FROM requirements WHERE id = ?", (new_id,))[0]
        target["acceptance"] = draft["acceptance"]
        target["change_points"] = draft["change_points"]

    task_out: dict[str, Any] | None = None
    if (
        target is not None
        and _open_task_count(led, workspace_id) == 0
        and target.get("status") in ("proposed", "building")
    ):
        if led.open_task_for_requirement(int(target["id"])) is None:
            task_id = _create_task(settings, led, target, workspace_id=workspace_id)
            task_out = {"id": task_id, "req_id": str(target["req_id"]), "status": "queued"}
    message = (
        f"种子已更新到 v{seed_version}（变更：{'、'.join(changed) or '无正文差异'}）。"
        f"管家已{'更新' if card and card['action'] == 'updated' else '创建' if card else '检查'}需求卡"
        f"{' ' + card['req_id'] if card else ''}；"
        + (f"并派发任务 #{task_out['id']}。" if task_out else "当前无需派发新任务。")
    )
    led.audit(
        "steward",
        "seed_reviewed",
        f"seed:v{seed_version}",
        {"changed": changed, "card": card, "task": task_out, "by": username},
        workspace_id=workspace_id,
    )
    return {"card": card, "task": task_out, "message": message}


MIN_FEED_CHARS = 20
MAX_FEED_CHARS = 4000


def feed_item(
    settings: Settings,
    *,
    text: str,
    url: str = "",
    title: str = "",
    username: str,
    workspace_id: str = "",
) -> dict[str, Any]:
    """Queue one operator-fed world item (world-supply plan E).

    The item joins the next Scout cycle's world pool via the feed inbox and goes
    through the same injection scan / planner drafting as any external item; the
    operator channel only guarantees supply and a human-checked topic, it does
    not bypass any gate.
    """
    from . import injection_scan, world

    body = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text or "")).strip()
    if len(body) < MIN_FEED_CHARS:
        raise ActionError(f"feed text is too short (min {MIN_FEED_CHARS} chars)")
    if len(body) > MAX_FEED_CHARS:
        raise ActionError(f"feed text is too long (max {MAX_FEED_CHARS} chars)")
    link = str(url or "").strip()
    if link and not re.match(r"^https?://", link):
        raise ActionError("feed url must start with http:// or https://")
    if title:
        shown = str(title).strip()[:120]
    elif link:
        shown = re.sub(r"^https?://", "", link).split("/")[0] + " · 人工投料"
    else:
        shown = (body.splitlines()[0] if body else "")[:60] or "人工投料"
    digest = hashlib.sha1((link or body).encode("utf-8")).hexdigest()[:12]
    external_id = f"operator:{digest}"
    scan = injection_scan.scan_text(body)
    item = {
        "external_id": external_id,
        "source": "operator",
        "title": shown,
        "url": link,
        "summary": body[:MAX_FEED_CHARS],
        "published": datetime.now(timezone.utc).isoformat(),
    }
    inbox_name = None
    if workspace_id:
        from . import workspace as _ws_mod

        prof = _ws_mod.get_profile(workspace_id, settings.state_dir)  # unknown => raises
        if getattr(prof, "status", "active") not in ("incubating", "active"):
            raise ActionError(f"实例当前状态为 {prof.status}，不接受投料")
        inbox_name = f"world_feed.{workspace_id}.json"
    led = Ledger(settings.ledger_path)
    try:
        depth = world.append_feed_item(settings.state_dir, item, inbox_name=inbox_name)
        led.audit(
            username,
            "feed_created",
            external_id,
            {
                "title": shown[:80],
                "url": link[:200],
                "chars": len(body),
                "injection_suspicious": bool(scan.get("suspicious")),
                "workspace": workspace_id or "self",
            },
            workspace_id=workspace_id or "self",
        )
    finally:
        led.close()
    result: dict[str, Any] = {
        "ok": True,
        "external_id": external_id,
        "queue_depth": depth,
        "title": shown,
    }
    if scan.get("suspicious"):
        result["warning"] = "内容含疑似注入指令，已标记；planner 草稿阶段会再次拦截"
    return result


def save_seed(settings: Settings, content: str, *, username: str, workspace_id: str = "") -> dict[str, Any]:
    text = str(content or "")
    if len(text.strip()) < MIN_SEED_CHARS:
        raise ActionError(f"seed content is too short (min {MIN_SEED_CHARS} chars)")
    if len(text) > MAX_SEED_CHARS:
        raise ActionError(f"seed content is too long (max {MAX_SEED_CHARS} chars)")
    repo = Path(settings.repo_root)
    path = repo / seed.SEED_RELPATH
    path.parent.mkdir(parents=True, exist_ok=True)
    ws = workspace_id or None
    led = Ledger(settings.ledger_path)
    try:
        auth.ensure_defaults(led)
        current = led.get_seed_current(ws)
        old_content = str(current.get("content") or "") if current else ""
        path.write_text(text, encoding="utf-8")
        info = seed.load_seed(repo)
        info = seed.scope_info(info, ws)
        version = seed.ensure_seed_version(led, info, workspace_id=ws)
        led.audit(
            username,
            "seed_updated",
            f"seed:v{version}",
            {"sha256": str(info.get("sha256") or "")[:16], "chars": len(text)},
            workspace_id=ws,
        )
        if runtime_settings.get_bool(led, "seed_auto_review.enabled", True):
            reviewed = _review_seed(
                settings,
                led,
                username=username,
                old_content=old_content,
                new_content=text,
                seed_version=version,
                seed_info=info,
                workspace_id=ws,
            )
        else:
            led.audit("steward", "seed_review_skipped", f"seed:v{version}", {"by": username, "reason": "disabled"}, workspace_id=ws)
            reviewed = {
                "card": None,
                "task": None,
                "message": f"种子已更新到 v{version}；管家自动评审已在系统设置中关闭，未创建/更新需求卡或派发任务。",
            }
        return {
            "schema_version": auth.AUTH_SCHEMA_VERSION,
            "ok": True,
            "seed_version": version,
            "sha256": str(info.get("sha256") or "")[:16],
            "changed_sections": _changed_sections(old_content, text),
            **reviewed,
        }
    finally:
        led.close()


def _create_chat_requirement(settings: Settings, led: Ledger, *, username: str, content: str, draft: dict[str, Any] | None = None) -> dict[str, Any]:
    draft = draft or {}
    title = str(draft.get("title") or content.strip().splitlines()[0][:70] or "人工需求").strip()[:120]
    if not title:
        title = "人工需求"
    draft = {
        "title": title,
        "source": "operator_chat",
        "source_url": "",
        "priority": str(draft.get("priority") or "medium") if str(draft.get("priority") or "medium") in ("high", "medium", "low") else "medium",
        "motivation": str(draft.get("motivation") or content)[:2000],
        "acceptance": [str(item) for item in (draft.get("acceptance") or []) if str(item).strip()]
        or ["按人工指令完成改动并通过 ci 与回归测试", "改动可在控制台与审计记录中核验"],
        "change_points": [str(item) for item in (draft.get("change_points") or []) if str(item).strip()] or ["(由 Artisan 分析)"],
        "node_id": "",
    }
    req_id = _unique_req_id(led, "chat")
    path = _write_requirement(settings, req_id, draft)
    led.add_requirement(
        {
            "req_id": req_id,
            "title": draft["title"],
            "source": "operator_chat",
            "source_url": "",
            "priority": draft["priority"],
            "status": "proposed",
            "md_path": str(path),
            "motivation": draft["motivation"],
            "acceptance": draft["acceptance"],
            "change_points": draft["change_points"],
            "node_id": "",
        }
    )
    led.audit(
        username,
        "requirement_created",
        f"requirement:{req_id}",
        {"title": draft["title"], "source": "operator_chat", "via": "steward_chat"},
    )
    return {"req_id": req_id, "title": draft["title"]}


def chat_with_steward(
    settings: Settings, content: str, *, username: str, create_requirement: bool = False
) -> dict[str, Any]:
    text = str(content or "").strip()
    if not text:
        raise ActionError("message is empty")
    if len(text) > MAX_CHAT_CHARS:
        raise ActionError(f"message is too long (max {MAX_CHAT_CHARS} chars)")
    led = Ledger(settings.ledger_path)
    try:
        auth.ensure_defaults(led)
        user_msg = auth.add_chat(led, "user", text, username=username)
        info = seed.load_seed(settings.repo_root)
        recent = [row["req_id"] + " " + str(row["title"]) for row in led.list_requirements(limit=8)]
        reply = ""
        draft: dict[str, Any] | None = None
        llm_error = ""
        if settings.llm_api_key and runtime_settings.get_bool(led, "chat_llm.enabled", True):
            try:
                from .llm import LLMClient, ledger_trace_sink

                client = LLMClient(
                    settings, timeout=40, max_retries=1, role="console",
                    trace=ledger_trace_sink(settings.ledger_path),
                )
                system = (
                    "你是 Molt 造物者的管家 Steward。人类通过对话提出需求或纠偏。"
                    "请只返回 JSON：{\"reply\": \"中文回复\", \"requirement\": null 或 "
                    "{\"title\": \"简短标题\", \"motivation\": \"动机\", \"priority\": \"high|medium|low\", "
                    "\"acceptance\": [\"验收标准\"], \"change_points\": [\"可能改动点\"]}}。"
                    "只有明确的新需求/纠偏才生成 requirement，闲聊或提问返回 null。"
                )
                context = (
                    f"种子目标：{str(info.get('goal') or '')[:600]}\n"
                    f"最近需求：{'; '.join(recent)[:600]}\n"
                    f"人类消息：{text}"
                )
                raw = client.complete_json(system, context, temperature=0.2, max_tokens=800, reasoning_effort="low", purpose="chat")
                if isinstance(raw, dict):
                    reply = str(raw.get("reply") or "").strip()
                    req = raw.get("requirement")
                    if isinstance(req, dict) and str(req.get("title") or "").strip():
                        draft = req
            except Exception as exc:
                llm_error = f"{type(exc).__name__}: {exc}"
        if not reply:
            reply = (
                f"已收到并记录你的指令：「{text[:160]}」。"
                + ("当前未启用 LLM 或调用失败，管家以规则模式响应；" if llm_error or not settings.llm_api_key else "")
                + ("已按指令创建需求卡。" if create_requirement else "如需据此生成需求卡，请勾选「同时创建需求卡」再发送。")
            )
        created: dict[str, Any] | None = None
        if create_requirement and draft is None:
            draft = {"title": text.splitlines()[0][:70], "motivation": text, "priority": "medium"}
        if draft is not None:
            created = _create_chat_requirement(settings, led, username=username, content=text, draft=draft)
            reply = (reply + f" 已创建需求卡 {created['req_id']}（{created['title']}）。").strip()
        steward_msg = auth.add_chat(led, "steward", reply, username="steward", req_id=(created or {}).get("req_id", ""))
        led.audit(
            username,
            "steward_chat",
            "steward:chat",
            {"chars": len(text), "req_id": (created or {}).get("req_id", ""), "llm_error": llm_error[:120]},
        )
        return {
            "schema_version": auth.AUTH_SCHEMA_VERSION,
            "ok": True,
            "reply": reply,
            "req_id": (created or {}).get("req_id", ""),
            "messages": [user_msg, steward_msg],
        }
    finally:
        led.close()


def get_chat(settings: Settings, *, limit: int = 50) -> dict[str, Any]:
    led = Ledger(settings.ledger_path)
    try:
        auth.ensure_defaults(led)
        messages = auth.list_chat(led, limit=limit)
    finally:
        led.close()
    return {"schema_version": auth.AUTH_SCHEMA_VERSION, "messages": messages}


def control_loop(settings: Settings, action: str, *, username: str) -> dict[str, Any]:
    action = str(action or "").strip().lower()
    if action not in ("start", "stop"):
        raise ActionError("action must be start or stop")
    led = Ledger(settings.ledger_path)
    try:
        auth.ensure_defaults(led)
        if action == "stop":
            led.set_meta(HALT_KEY, "1")
            led.set_meta(HALT_REASON_KEY, "operator_stop")
            led.set_meta(HALT_SINCE_KEY, utcnow())
            led.audit(username, "operator_stop", "molt:loop", {"by": username})
            halted, reason, since = True, "operator_stop", led.get_meta(HALT_SINCE_KEY, "")
        else:
            led.set_meta(HALT_KEY, "")
            led.set_meta(HALT_REASON_KEY, "")
            led.set_meta(HALT_SINCE_KEY, "")
            led.set_meta("scout_idle_streak", "0")
            led.audit(username, "operator_start", "molt:loop", {"by": username})
            halted, reason, since = False, "", ""
        return {
            "schema_version": auth.AUTH_SCHEMA_VERSION,
            "ok": True,
            "action": action,
            "halted": halted,
            "reason": reason,
            "since": since,
        }
    finally:
        led.close()


def request_rollback(settings: Settings, version: str, *, username: str) -> dict[str, Any]:
    target = str(version or "").strip()
    if not target or "/" in target or "\\" in target or target in (".", ".."):
        raise ActionError("invalid version name")
    root = sandbox.versions_root(settings.repo_root)
    snapshot = sandbox.version_src(settings.repo_root, target)
    if not (snapshot / "molt").is_dir():
        raise ActionError(f"version snapshot not found: {target}")
    led = Ledger(settings.ledger_path)
    try:
        auth.ensure_defaults(led)
        active = led.get_meta("active_version", "")
        if target == active:
            raise ActionError("target version is already active")
        if led.get_meta("pending_version", "") == target:
            raise ActionError("target version is already pending")
        led.set_meta("pending_version", target)
        led.set_meta("pending_previous", active or led.get_meta("previous_version", ""))
        led.set_meta("pending_req", "")
        led.audit(
            username,
            "rollback_requested",
            f"version:{target}",
            {"previous": active, "by": username, "origin": "console"},
        )
        return {
            "schema_version": auth.AUTH_SCHEMA_VERSION,
            "ok": True,
            "pending_version": target,
            "previous_version": active,
            "snapshot": str(root / target),
        }
    finally:
        led.close()
