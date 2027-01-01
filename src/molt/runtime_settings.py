"""Runtime system settings (1.2.0): Scout cadence and feature switches stored in the Ledger.

Precedence: console override (``settings`` table) > environment/.env > code default. Values are read
hot at loop boundaries so changing them in the console does not require restarting roles or deploying
a new snapshot. Safety gates (audit chain, verify_release, redline, secret hygiene, regression guard,
frozen kernel) are intentionally NOT toggleable here.
"""

from __future__ import annotations

from typing import Any

from .config import env_map
from .ledger import utcnow

SETTINGS_SCHEMA_VERSION = 1


def _def(
    key: str,
    group: str,
    kind: str,
    default: Any,
    label_zh: str,
    label_en: str,
    desc_zh: str,
    desc_en: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    env: tuple[str, ...] = (),
    module: str = "",
) -> dict[str, Any]:
    return {
        "key": key,
        "group": group,
        "kind": kind,
        "default": default,
        "min": minimum,
        "max": maximum,
        "env": env,
        "module": module,
        "label_zh": label_zh,
        "label_en": label_en,
        "desc_zh": desc_zh,
        "desc_en": desc_en,
    }


DEFINITIONS: tuple[dict[str, Any], ...] = (
    _def(
        "scout.interval_seconds",
        "scheduling",
        "int",
        7200,
        "Scout 轮询间隔（秒）",
        "Scout poll interval (seconds)",
        "每轮世界巡查的基准间隔；保存后在 Scout 下一次休眠检查点热生效（无需重启）。",
        "Base interval between world scans; takes effect hot at Scout's next sleep check (no restart).",
        minimum=60,
        maximum=86400,
        env=("MOLT_SCOUT_INTERVAL_SECONDS", "MOLT_INTERVAL_SECONDS"),
        module="scout",
    ),
    _def(
        "scout.queue_target",
        "scheduling",
        "int",
        4,
        "需求队列水位",
        "Requirement queue target",
        "连续供给水位：proposed+building 的需求数低于该值时 Scout 每个 tick 尝试各来源补卡，达到后待机；0 关闭水位控制。",
        "Supply watermark: below this many proposed+building requirements Scout tries its sources every tick; at/above it Scout idles. 0 disables the watermark.",
        minimum=0,
        maximum=50,
        module="scout",
    ),
    _def(
        "scout.introspect_cooldown_seconds",
        "scheduling",
        "int",
        3600,
        "自省缺口卡冷却（秒）",
        "Introspect cooldown (seconds)",
        "世界源无新条目且无待办时，从功能树 seed 节点生成「节点缺口」需求卡的最小间隔。",
        "Minimum interval between feature-tree gap cards when the world has nothing fresh and nothing is pending.",
        minimum=0,
        maximum=604800,
        module="scout",
    ),
    _def(
        "scout.idle_halt_seconds",
        "scheduling",
        "int",
        0,
        "空闲停止阈值（秒，0=禁用）",
        "Idle halt threshold (seconds, 0=off)",
        "世界长期无新条目且账本无待办时请求 Anchor 停止全体角色的阈值；0 表示禁用（只有人工暂停才停）。",
        "Threshold for requesting Anchor to halt all roles when the world has no new items and no work is pending; 0 disables it (operator pause only).",
        minimum=3600,
        maximum=604800,
        env=("MOLT_IDLE_HALT_SECONDS",),
        module="scout",
    ),
    _def(
        "world.refresh_seconds",
        "scheduling",
        "int",
        21600,
        "世界抓取缓存 TTL（秒）",
        "World fetch cache TTL (seconds)",
        "世界源结果的缓存有效期；TTL 内复用缓存不再联网，防止重启与高频轮询烧穿日预算。0 表示禁用缓存。",
        "TTL of the world source cache; within it, cycles serve from cache without network, so restarts and fast polling cannot drain the daily budget. 0 disables caching.",
        minimum=0,
        maximum=86400,
        module="world",
    ),
    _def(
        "nova.enabled",
        "features",
        "bool",
        False,
        "孵化模式（Nova）",
        "Incubation mode (Nova)",
        "总闸：关闭时不能播种/运行新项目实例；开启后每个实例以独立进程孵化，与自迭代共享预算池。",
        "Master switch: while off, no new project can be seeded or incubated; when on, each instance runs as its own process sharing the global budget pool.",
    ),
    _def(
        "nova.daily_llm_calls_per_instance",
        "features",
        "int",
        240,
        "单实例日 LLM 调用上限",
        "Daily LLM calls per instance",
        "孵化熔断：单个实例一天内 LLM 调用达到该上限后自动暂停（status=paused），次日人工恢复或 resume。0 表示不限。",
        "Incubation breaker: an instance auto-pauses (status=paused) once its daily LLM calls reach this cap; resume manually the next day. 0 disables the cap.",
        minimum=0,
        maximum=5000,
        module="nova",
    ),
    _def(
        "nova.max_consecutive_failures",
        "features",
        "int",
        3,
        "连续失败熔断阈值",
        "Consecutive failure breaker threshold",
        "孵化熔断：实例最近连续 N 个任务 failed（无 merged/rejected 收尾）时自动暂停，防止在错误方向上烧预算。",
        "Incubation breaker: auto-pause an instance after N most recent consecutive failed tasks, preventing budget burn on a wrong direction.",
        minimum=1,
        maximum=20,
        module="nova",
    ),
    _def(
        "workshop.max_incubating",
        "features",
        "int",
        2,
        "孵化并行上限",
        "Max parallel incubating workspaces",
        "工坊里同时运行的孵化项目上限；自进化（宿主）与孵化互斥，二者不能同时运行。",
        "Maximum incubating workspaces running at once; the host (self) and incubation are mutually exclusive.",
        minimum=0,
        maximum=10,
        module="workshop",
    ),
    _def(
        "llm.daily_token_budget",
        "budget",
        "int",
        1500000,
        "每日 LLM token 上限（0=不限）",
        "Daily LLM token budget (0=unlimited)",
        "按 llm_trace 当日 SUM(tokens) 计；耗尽后 scout 不调模型、steward 评审延后、artisan 任务回队列不计 attempts。0 表示不限。",
        "Daily token cap from llm_trace SUM(tokens); when exhausted scout skips the model, steward defers reviews, artisan re-queues without attempts. 0 = unlimited.",
        minimum=0,
        maximum=100000000,
        module="budget",
    ),
    _def(
        "scout.llm_reserve",
        "budget",
        "int",
        30,
        "Scout 预算预留（次/日）",
        "Scout LLM budget reserve",
        "从每日 LLM 调用上限里为需求生产预留的次数：artisan/steward 只能花剩余额度，scout 永远能用满全局上限。",
        "Calls reserved inside the daily LLM cap for requirement production: artisan/steward may only spend the remainder; scout keeps access to the full cap.",
        minimum=0,
        maximum=1000,
        module="budget",
    ),
    _def(
        "llm.daily_budget",
        "budget",
        "int",
        120,
        "每日 LLM 调用上限",
        "Daily LLM call cap",
        "宿主与全部孵化实例共享的每日 LLM 调用次数（UTC 日，默认 120 ≈ 15–20 个任务尝试）。"
        "耗尽后 scout 不调模型、steward 评审延后、artisan 任务回队列不计 attempts；0 表示不限。",
        "Daily LLM call cap shared by host and all incubating instances (UTC day, default 120 ≈ 15–20 task attempts). "
        "When exhausted scout skips the model, steward defers reviews, artisan re-queues without attempts; 0 = unlimited.",
        minimum=0,
        maximum=5000,
        env=("MOLT_LLM_BUDGET_MAX",),
        module="budget",
    ),
    _def(
        "scout.enabled",
        "features",
        "bool",
        True,
        "世界巡查（Scout）",
        "World scanning (Scout)",
        "关闭后 Scout 不抓取世界、不调用 LLM；Anchor 监督与心跳保持不变。",
        "When off, Scout skips world fetching and LLM calls; Anchor supervision and heartbeats continue.",
        module="scout",
    ),
    _def(
        "sources.arxiv.enabled",
        "features",
        "bool",
        True,
        "arXiv 数据源",
        "arXiv source",
        "关闭后世界抓取跳过 arXiv，既有游标与已见记录保留。",
        "When off, world collection skips arXiv; existing cursors and seen ids are preserved.",
        module="world",
    ),
    _def(
        "sources.github.enabled",
        "features",
        "bool",
        True,
        "GitHub Releases 数据源",
        "GitHub Releases source",
        "关闭后世界抓取跳过 GitHub Releases。",
        "When off, world collection skips GitHub Releases.",
        module="world",
    ),
    _def(
        "steward.enabled",
        "features",
        "bool",
        True,
        "任务管理与验收（Steward）",
        "Task management & review (Steward)",
        "关闭后 Steward 暂停派单/验收/合并 tick，不再修改需求与任务状态。",
        "When off, Steward pauses dispatch/review/merge ticks and stops changing requirements/tasks.",
        module="steward",
    ),
    _def(
        "steward.proof_gate",
        "features",
        "bool",
        True,
        "行为证明门（新增测试须在基线失败）",
        "Behavior proof gate (added tests must fail on base)",
        "开启后，Artisan 新增的自动测试会在合并前于基线提交重跑：基线已通过的测试不构成改动证据，任务被拒绝并重新排单；git/环境异常自动跳过，不阻塞合并。",
        "When on, tests added by the Artisan are re-run on the base commit before merging: a test that already passes on base is not proof, so the task is rejected; git/environment failures skip the gate instead of blocking.",
        module="steward",
    ),
    _def(
        "review.second_opinion",
        "features",
        "bool",
        True,
        "独立第二意见复审",
        "Independent second-opinion review",
        "开启后，第一审判定通过时再调用一次独立复审（安全/正确性 + 可维护性），两者都通过才合并；复审不可用或预算不足时不阻塞。",
        "When on, a satisfied first verdict is checked by an independent second reviewer (safety/correctness + maintainability) and both must agree; an unavailable reviewer or exhausted budget never blocks the merge.",
        module="steward",
    ),
    _def(
        "web.node_gate",
        "features",
        "bool",
        True,
        "控制台 node 门（lint/typecheck/vitest/build）",
        "Console node gate (lint/typecheck/vitest/build)",
        "开启后，涉及 web/ 的候选在有 web/node_modules 时会跑 eslint + tsc + vitest + next build + 首屏预算；缺少 node_modules/npm 时自动跳过且不阻塞合并。",
        "When on, candidates touching web/ run eslint + tsc + vitest + next build + the first-load budget when web/node_modules exists; a missing toolchain is skipped and never blocks the merge.",
        module="steward",
    ),
    _def(
        "web.build_gate",
        "features",
        "bool",
        True,
        "控制台构建门（next build + 发布 web/out）",
        "Console build gate (next build + publish web/out)",
        "开启后 node 门会执行 next build 并把构建产物在合并后发布到 web/out（控制台立即生效）；关闭后只做静态/单测检查，web/out 需人工构建。",
        "When on, the node gate runs next build and publishes the export to web/out after a merge; when off, only static/unit checks run and web/out must be built by hand.",
        module="steward",
    ),
    _def(
        "artisan.enabled",
        "features",
        "bool",
        True,
        "工匠执行任务（Artisan）",
        "Task execution (Artisan)",
        "关闭后 Artisan 不领取新任务，队列中的任务保持排队。",
        "When off, Artisan does not lease new tasks; queued tasks stay queued.",
        module="artisan",
    ),
    _def(
        "experience.enabled",
        "features",
        "bool",
        True,
        "三层经验晋升（Episode/Lesson/Workflow）",
        "Experience promotion (Episode/Lesson/Workflow)",
        "关闭后停止记录 episode 与晋升 lesson/workflow；已有知识仍可读。",
        "When off, episode recording and lesson/workflow promotion stop; existing knowledge remains readable.",
        module="experience",
    ),
    _def(
        "injection_scan.enabled",
        "features",
        "bool",
        True,
        "提示词注入扫描",
        "Prompt injection scanning",
        "关闭后外部条目不做注入扫描（保留 untrusted 包裹）；建议保持开启。",
        "When off, external items skip injection scanning (untrusted wrapping remains); keep enabled by default.",
        module="planner",
    ),
    _def(
        "seed_auto_review.enabled",
        "features",
        "bool",
        True,
        "种子保存后自动管家评审",
        "Auto Steward review on seed save",
        "关闭后种子在线编辑只保存文件并记录版本，不自动建/更需求卡或派任务。",
        "When off, online seed editing only saves the file and records a version without review/task dispatch.",
        module="console_actions",
    ),
    _def(
        "chat_llm.enabled",
        "features",
        "bool",
        True,
        "管家对话调用 LLM",
        "Steward chat uses LLM",
        "关闭后对话走规则回复；勾选创建需求卡仍生效。",
        "When off, chat falls back to rule replies; requirement card creation still works.",
        module="console_actions",
    ),
    _def(
        "requirements.blocked_requeue_hours",
        "scheduling",
        "int",
        6,
        "blocked 卡超时回队（小时）",
        "Blocked card requeue timeout (hours)",
        "blocked 需求卡滞留超过该小时数后，Scout 每个供给 tick 自动将其回队为 proposed（受回队次数上限约束）；0 关闭回队。",
        "Hours a blocked requirement may sit before Scout's supply tick requeues it to proposed (bounded by the retry cap); 0 disables requeueing.",
        minimum=0,
        maximum=168,
        module="scout",
    ),
    _def(
        "requirements.blocked_requeue_max",
        "scheduling",
        "int",
        1,
        "blocked 卡回队次数上限",
        "Blocked card requeue cap",
        "同一张 blocked 需求卡最多被自动回队的次数，防止 blocked⇄proposed 乒乓烧预算；超限后只能人工解冻。",
        "Maximum automatic requeues per blocked card, preventing blocked/proposed ping-pong from burning budget; beyond it only manual unblock remains.",
        minimum=0,
        maximum=5,
        module="scout",
    ),
)

BY_KEY: dict[str, dict[str, Any]] = {item["key"]: item for item in DEFINITIONS}
GROUPS: tuple[tuple[str, str, str], ...] = (
    ("scheduling", "调度设置", "Schedule"),
    ("budget", "预算", "Budget"),
    ("features", "功能开关", "Feature switches"),
)


class SettingsError(ValueError):
    """User-facing validation error for settings updates."""


def definitions() -> list[dict[str, Any]]:
    return [dict(item) for item in DEFINITIONS]


def normalize(key: str, raw: Any) -> Any:
    item = BY_KEY.get(key)
    if item is None:
        raise SettingsError(f"unknown setting: {key}")
    if item["kind"] == "bool":
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)) and raw in (0, 1):
            return bool(raw)
        text = str(raw).strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
        raise SettingsError(f"{key} must be a boolean")
    if item["kind"] == "int":
        if isinstance(raw, bool):
            raise SettingsError(f"{key} must be an integer")
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError):
            raise SettingsError(f"{key} must be an integer")
        if item["min"] is not None and value < int(item["min"]):
            raise SettingsError(f"{key} must be >= {item['min']}")
        if item["max"] is not None and value > int(item["max"]):
            raise SettingsError(f"{key} must be <= {item['max']}")
        return value
    return str(raw)


def _from_env(item: dict[str, Any]) -> Any:
    env = env_map()
    for name in item.get("env") or ():
        raw = env.get(name)
        if raw is None or str(raw).strip() == "":
            continue
        try:
            return normalize(item["key"], raw)
        except SettingsError:
            continue
    return None


def _override(led: Any, key: str) -> tuple[Any, str, str, str] | None:
    try:
        rows = led.rows(
            "SELECT value, updated_by, updated_at FROM settings WHERE key = ?", (key,)
        )
    except Exception:
        return None
    if not rows:
        return None
    item = BY_KEY[key]
    try:
        value = normalize(key, rows[0]["value"])
    except SettingsError:
        return None
    return value, str(rows[0]["updated_by"] or ""), str(rows[0]["updated_at"] or ""), item["kind"]


def effective(led: Any, key: str) -> tuple[Any, str]:
    """Return (value, source) where source is console | env | default."""
    item = BY_KEY.get(key)
    if item is None:
        raise SettingsError(f"unknown setting: {key}")
    override = _override(led, key)
    if override is not None:
        return override[0], "console"
    env_value = _from_env(item)
    if env_value is not None:
        return env_value, "env"
    return item["default"], "default"


def get_int(led: Any, key: str, default: int | None = None) -> int:
    try:
        value, _source = effective(led, key)
        return int(value)
    except Exception:
        if default is not None:
            return int(default)
        raise


def get_bool(led: Any, key: str, default: bool = True) -> bool:
    try:
        value, _source = effective(led, key)
        return bool(value)
    except Exception:
        return bool(default)


def list_settings(led: Any) -> dict[str, Any]:
    """Full settings payload for the console (effective values + source + overrides)."""
    overrides: dict[str, dict[str, Any]] = {}
    try:
        for row in led.rows("SELECT key, value, updated_by, updated_at FROM settings"):
            overrides[str(row["key"])] = {
                "value": row["value"],
                "updated_by": str(row["updated_by"] or ""),
                "updated_at": str(row["updated_at"] or ""),
            }
    except Exception:
        overrides = {}
    groups: list[dict[str, Any]] = []
    for gid, gzh, gen in GROUPS:
        items: list[dict[str, Any]] = []
        for item in DEFINITIONS:
            if item["group"] != gid:
                continue
            value, source = effective(led, item["key"])
            override = overrides.get(item["key"])
            env_value = _from_env(item)
            items.append(
                {
                    "key": item["key"],
                    "kind": item["kind"],
                    "value": value,
                    "default": item["default"],
                    "env_value": env_value,
                    "source": source,
                    "min": item["min"],
                    "max": item["max"],
                    "module": item["module"],
                    "label_zh": item["label_zh"],
                    "label_en": item["label_en"],
                    "desc_zh": item["desc_zh"],
                    "desc_en": item["desc_en"],
                    "updated_by": (override or {}).get("updated_by", ""),
                    "updated_at": (override or {}).get("updated_at", ""),
                }
            )
        groups.append({"id": gid, "label_zh": gzh, "label_en": gen, "items": items})
    return {"schema_version": SETTINGS_SCHEMA_VERSION, "groups": groups}


def update_settings(led: Any, updates: dict[str, Any], username: str) -> list[dict[str, Any]]:
    if not isinstance(updates, dict) or not updates:
        raise SettingsError("updates must be a non-empty object")
    normalized: dict[str, Any] = {}
    for key, raw in updates.items():
        if key not in BY_KEY:
            raise SettingsError(f"unknown setting: {key}")
        normalized[key] = normalize(key, raw)
    changed: list[dict[str, Any]] = []
    for key, value in normalized.items():
        old_value, old_source = effective(led, key)
        if old_value == value and old_source == "console":
            continue
        led.conn.execute(
            "INSERT INTO settings(key, value, updated_by, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_by = excluded.updated_by, "
            "updated_at = excluded.updated_at",
            (key, str(value), username, utcnow()),
        )
        led.audit(
            username,
            "settings_updated",
            f"settings:{key}",
            {"key": key, "old": old_value, "old_source": old_source, "new": value, "by": username},
        )
        changed.append({"key": key, "old": old_value, "new": value})
    led.conn.commit()
    return changed


def reset_settings(led: Any, keys: list[str] | None, username: str) -> list[dict[str, Any]]:
    selected = list(keys) if keys else [item["key"] for item in DEFINITIONS]
    for key in selected:
        if key not in BY_KEY:
            raise SettingsError(f"unknown setting: {key}")
    changed: list[dict[str, Any]] = []
    for key in selected:
        rows = led.rows("SELECT value FROM settings WHERE key = ?", (key,))
        if not rows:
            continue
        old_value, _source = effective(led, key)
        led.conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        led.conn.commit()
        new_value, new_source = effective(led, key)
        led.audit(
            username,
            "settings_reset",
            f"settings:{key}",
            {"key": key, "old": old_value, "new": new_value, "source": new_source, "by": username},
        )
        changed.append({"key": key, "old": old_value, "new": new_value})
    return changed
