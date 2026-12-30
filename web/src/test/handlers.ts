import { http, HttpResponse } from "msw";
import artifact from "./fixtures/artifact.json";
import eventsFixture from "./fixtures/events.json";
import features from "./fixtures/features.json";
import knowledge from "./fixtures/knowledge.json";
import ops from "./fixtures/ops.json";
import requirementDetail from "./fixtures/requirement_detail.json";
import requirements from "./fixtures/requirements.json";
import seed from "./fixtures/seed.json";
import sources from "./fixtures/sources.json";
import summary from "./fixtures/summary.json";
import taskDetail from "./fixtures/task_detail.json";
import tasks from "./fixtures/tasks.json";
import versions from "./fixtures/versions.json";

type Item = { status?: string; kind?: string; actor?: string; action?: string; entity?: string; id?: number };

export const meFixture = {
  schema_version: 1,
  user: {
    id: 1,
    username: "admin",
    role: "admin",
    display_name: "Administrator",
    created_at: "2026-12-24T00:00:00+00:00",
    updated_at: "2026-12-24T00:00:00+00:00",
  },
  menus: [
    { id: 1, key: "overview", route: "/", label_zh: "总览", label_en: "Overview", sort_order: 1, enabled: true },
    { id: 2, key: "seed", route: "/seed", label_zh: "种子", label_en: "Seed", sort_order: 2, enabled: true },
    { id: 3, key: "sources", route: "/sources", label_zh: "世界源", label_en: "World Sources", sort_order: 3, enabled: true },
    { id: 4, key: "roles", route: "/roles", label_zh: "角色", label_en: "Roles", sort_order: 4, enabled: true },
    { id: 5, key: "requirements", route: "/requirements", label_zh: "需求", label_en: "Requirements", sort_order: 5, enabled: true },
    { id: 6, key: "features", route: "/features", label_zh: "功能树", label_en: "Feature Tree", sort_order: 6, enabled: true },
    { id: 7, key: "knowledge", route: "/knowledge", label_zh: "知识", label_en: "Knowledge", sort_order: 7, enabled: true },
    { id: 8, key: "tasks", route: "/tasks", label_zh: "任务", label_en: "Tasks", sort_order: 8, enabled: true },
    { id: 9, key: "versions", route: "/versions", label_zh: "版本", label_en: "Versions", sort_order: 9, enabled: true },
    { id: 10, key: "events", route: "/events", label_zh: "事件", label_en: "Events", sort_order: 10, enabled: true },
    { id: 11, key: "settings", route: "/settings", label_zh: "系统设置", label_en: "System Settings", sort_order: 11, enabled: true },
    { id: 12, key: "ops", route: "/ops", label_zh: "运行状态", label_en: "Ops", sort_order: 12, enabled: true },
  ],
};

function settingItem(
  key: string,
  kind: "int" | "bool",
  value: number | boolean,
  labelZh: string,
  labelEn: string,
  descZh: string,
  descEn: string,
  extra: Record<string, unknown> = {},
) {
  return {
    key,
    kind,
    value,
    default: value,
    env_value: null,
    source: "default",
    min: null,
    max: null,
    module: "",
    label_zh: labelZh,
    label_en: labelEn,
    desc_zh: descZh,
    desc_en: descEn,
    updated_by: "",
    updated_at: "",
    ...extra,
  };
}

export const settingsFixture = {
  schema_version: 1,
  role: "admin",
  groups: [
    {
      id: "scheduling",
      label_zh: "调度设置",
      label_en: "Schedule",
      items: [
        settingItem("scout.interval_seconds", "int", 7200, "Scout 轮询间隔（秒）", "Scout poll interval (seconds)", "每轮世界巡查的基准间隔", "Base interval between world scans", {
          min: 60,
          max: 86400,
          module: "scout",
        }),
        settingItem("scout.idle_halt_seconds", "int", 86400, "空闲停止阈值（秒）", "Idle halt threshold (seconds)", "世界长期无新条目时的停止阈值", "Idle halt threshold", {
          min: 3600,
          max: 604800,
          module: "scout",
        }),
      ],
    },
    {
      id: "features",
      label_zh: "功能开关",
      label_en: "Feature switches",
      items: [
        settingItem("scout.enabled", "bool", true, "世界巡查（Scout）", "World scanning (Scout)", "关闭后暂停世界抓取", "Pause world scanning", { module: "scout" }),
        settingItem("chat_llm.enabled", "bool", true, "管家对话调用 LLM", "Steward chat uses LLM", "关闭后走规则回复", "Rule-based replies when off", { module: "console_actions" }),
      ],
    },
  ],
};

function paginate(payload: { items: Item[]; total?: number }, url: URL, filterKey?: "status" | "kind") {
  const limit = Number(url.searchParams.get("limit") ?? "15");
  const offset = Number(url.searchParams.get("offset") ?? "0");
  const wanted = filterKey ? url.searchParams.get(filterKey) : null;
  const filtered = wanted ? payload.items.filter((item) => item[filterKey as "status" | "kind"] === wanted) : payload.items;
  const total = wanted ? filtered.length : (payload.total ?? payload.items.length);
  return {
    ...payload,
    total,
    limit,
    offset,
    items: filtered.slice(offset, offset + limit),
  };
}

const notFound = () => HttpResponse.json({ error: { code: "not_found", message: "unknown" } }, { status: 404 });

export const handlers = [
  http.get("*/api/auth/me", () => HttpResponse.json(meFixture)),
  http.post("*/api/auth/login", () => HttpResponse.json({ ...meFixture, ok: true })),
  http.post("*/api/auth/logout", () => HttpResponse.json({ schema_version: 1, ok: true })),
  http.post("*/api/auth/password", () => HttpResponse.json({ schema_version: 1, ok: true })),
  http.get("*/api/v1/chat", () => HttpResponse.json({ schema_version: 1, messages: [] })),
  http.post("*/api/v1/chat", async ({ request }) => {
    const body = (await request.json()) as { content?: string };
    const content = body?.content ?? "";
    const now = "2026-12-24T10:00:00+00:00";
    return HttpResponse.json({
      schema_version: 1,
      ok: true,
      reply: "已记录你的指令",
      req_id: "",
      messages: [
        { id: 1, ts: now, role: "user", username: "admin", content, req_id: "" },
        { id: 2, ts: now, role: "steward", username: "steward", content: "已记录你的指令", req_id: "" },
      ],
    });
  }),
  http.post("*/api/v1/seed", () =>
    HttpResponse.json({
      schema_version: 1,
      ok: true,
      seed_version: 2,
      sha256: "abc123",
      changed_sections: ["目标"],
      card: { action: "created", req_id: "REQ-TEST-seed", title: "seed card", status: "proposed" },
      task: { id: 99, req_id: "REQ-TEST-seed", status: "queued" },
      message: "种子已更新",
    }),
  ),
  http.post("*/api/v1/feed", async () =>
    HttpResponse.json({
      ok: true,
      external_id: "operator:abc123def456",
      queue_depth: 1,
      title: "自进化评估三层证据链 · 人工投料",
    }),
  ),
  http.post("*/api/v1/control", async ({ request }) => {
    const body = (await request.json()) as { action?: string };
    const halted = body?.action === "stop";
    return HttpResponse.json({
      schema_version: 1,
      ok: true,
      action: body?.action ?? "start",
      halted,
      reason: halted ? "operator_stop" : "",
      since: "",
    });
  }),
  http.post("*/api/v1/versions/rollback", async ({ request }) => {
    const body = (await request.json()) as { version?: string };
    return HttpResponse.json({
      schema_version: 1,
      ok: true,
      pending_version: body?.version ?? "",
      previous_version: versions.meta.active_version,
      snapshot: "",
    });
  }),
  http.get("*/api/v1/settings", () => HttpResponse.json(settingsFixture)),
  http.put("*/api/v1/settings", async ({ request }) => {
    const body = (await request.json()) as { updates?: Record<string, unknown> };
    const updates = body?.updates ?? {};
    return HttpResponse.json({
      ...settingsFixture,
      ok: true,
      changed: Object.entries(updates).map(([key, value]) => ({ key, old: null, new: value })),
    });
  }),
  http.post("*/api/v1/settings/reset", () => HttpResponse.json({ ...settingsFixture, ok: true, changed: [] })),
  http.get("*/api/v1/admin/users", () => HttpResponse.json({ schema_version: 1, items: [meFixture.user] })),
  http.post("*/api/v1/admin/users", async ({ request }) => {
    const body = (await request.json()) as { username?: string; role?: string };
    return HttpResponse.json({
      schema_version: 1,
      ok: true,
      user: { ...meFixture.user, id: 2, username: body?.username ?? "new", role: body?.role ?? "operator" },
    });
  }),
  http.put("*/api/v1/admin/users/:id", () => HttpResponse.json({ schema_version: 1, ok: true, user: meFixture.user })),
  http.delete("*/api/v1/admin/users/:id", () => HttpResponse.json({ schema_version: 1, ok: true })),
  http.get("*/api/v1/admin/menus", () => HttpResponse.json({ schema_version: 1, items: meFixture.menus })),
  http.post("*/api/v1/admin/menus", () => HttpResponse.json({ schema_version: 1, ok: true, menu: meFixture.menus[0] })),
  http.put("*/api/v1/admin/menus/:id", () => HttpResponse.json({ schema_version: 1, ok: true, menu: meFixture.menus[0] })),
  http.delete("*/api/v1/admin/menus/:id", () => HttpResponse.json({ schema_version: 1, ok: true })),
  http.get("*/api/v1/summary", () => HttpResponse.json(summary)),
  http.get("*/api/v1/requirements", ({ request }) => HttpResponse.json(paginate(requirements, new URL(request.url), "status"))),
  http.get("*/api/v1/requirements/:reqId", ({ params }) =>
    params.reqId === requirementDetail.requirement.req_id ? HttpResponse.json(requirementDetail) : notFound(),
  ),
  http.get("*/api/v1/tasks", ({ request }) => HttpResponse.json(paginate(tasks, new URL(request.url), "status"))),
  http.get("*/api/v1/tasks/:taskId", ({ params }) =>
    Number(params.taskId) === taskDetail.task.id ? HttpResponse.json(taskDetail) : notFound(),
  ),
  http.get("*/api/v1/tasks/:taskId/artifacts/:name", ({ params }) =>
    params.name === artifact.name ? HttpResponse.json(artifact) : notFound(),
  ),
  http.get("*/api/v1/events", ({ request }) => {
    const url = new URL(request.url);
    const limit = Number(url.searchParams.get("limit") ?? "40");
    const before = url.searchParams.get("before_id");
    const after = url.searchParams.get("after_id");
    const actor = url.searchParams.get("actor");
    const action = url.searchParams.get("action");
    let items = [...(eventsFixture.items as Item[])];
    if (actor) items = items.filter((item) => item.actor === actor);
    if (action) items = items.filter((item) => item.action === action);
    if (after) {
      const newer = items.filter((item) => (item.id ?? 0) > Number(after)).slice(0, limit);
      return HttpResponse.json({ ...eventsFixture, latest_id: eventsFixture.latest_id, has_more: false, next_before_id: null, items: newer });
    }
    if (before) items = items.filter((item) => (item.id ?? 0) < Number(before));
    const hasMore = items.length > limit;
    const page = items.slice(0, limit);
    return HttpResponse.json({
      ...eventsFixture,
      latest_id: eventsFixture.latest_id,
      has_more: hasMore,
      next_before_id: hasMore ? page[page.length - 1].id : null,
      items: page,
    });
  }),
  http.get("*/api/v1/role", ({ request }) => {
    const name = new URL(request.url).searchParams.get("name");
    if (name !== "scout" && name !== "steward" && name !== "artisan") return notFound();
    return HttpResponse.json({
      schema_version: 1,
      role: name,
      pid: 4242,
      online: true,
      heartbeat_age: 2.5,
      heartbeat_threshold: 900,
      activity: { doing: "fetching sources", detail: "per_source ok", phase: "fetching", task_id: null, req_id: "", since: "2026-12-29T03:00:00+00:00", age: 5 },
      restarts: 3,
      extras: { halted: false, halt_reason: "", idle_streak: 2, last_fresh_ts: "2026-12-28T20:00:00+00:00" },
      active_tasks: [],
      last_event: { id: 10, ts: "2026-12-29T03:00:00+00:00", actor: name, action: "cycle_done", entity: "scout:cycle", details_json: "{\"fresh\": 3}" },
      llm_today: { calls: 7, tokens: 4321 },
    });
  }),
  http.get("*/api/v1/role/log", ({ request }) => {
    const name = new URL(request.url).searchParams.get("name");
    if (name !== "scout" && name !== "steward" && name !== "artisan") return notFound();
    return HttpResponse.json({ schema_version: 1, role: name, size: 1024, text: "line one\nline two", shown: 2, truncated: false });
  }),
  http.get("*/api/v1/role/trace", ({ request }) => {
    const url = new URL(request.url);
    const name = url.searchParams.get("name");
    if (name !== "scout" && name !== "steward" && name !== "artisan") return notFound();
    const all: Record<string, unknown>[] = [
      { id: 3, ts: "2026-12-29T03:05:00+00:00", kind: "llm", role: name, task_id: 78, entity: null, purpose: "candidate_diff", model: "m", tokens: 3200, elapsed_s: 214.2, ok: false, error: "boom", in_chars: 1900, out_chars: 0, preview_in: "user…", preview_out: "" },
      { id: 2, ts: "2026-12-29T03:04:00+00:00", kind: "system", role: name, task_id: 78, entity: "task:78", purpose: "task_created", model: "", tokens: 0, elapsed_s: 0, ok: true, error: "", in_chars: 0, out_chars: 0, preview_in: "", preview_out: "{\"req_id\": \"REQ-7\"}" },
      { id: 1, ts: "2026-12-29T03:03:00+00:00", kind: "llm", role: name, task_id: null, entity: null, purpose: "planner", model: "m", tokens: 123, elapsed_s: 4.5, ok: true, error: "", in_chars: 1200, out_chars: 640, preview_in: "system…", preview_out: "{\"drafts\": 1}" },
    ];
    const wanted = url.searchParams.get("task");
    const items = wanted
      ? all.filter((item) => item.task_id === Number(wanted) || item.entity === `task:${wanted}`)
      : all;
    return HttpResponse.json({
      schema_version: 1,
      role: name,
      items,
      tasks: [{ id: 78, calls: 1 }],
    });
  }),
  http.get("*/api/v1/tasks/:taskId/trace", ({ params }) => {
    if (Number(params.taskId) !== 78) return notFound();
    return HttpResponse.json({
      schema_version: 1,
      task_id: 78,
      task: { id: 78, status: "merged", assignee: "artisan-1", attempts: 1 },
      requirement: { req_id: "REQ-7", title: "示例需求", status: "deployed" },
      items: [
        { id: 1, ts: "2026-12-29T03:03:00+00:00", kind: "llm", role: "artisan", task_id: 78, entity: null, purpose: "candidate_diff", model: "m", tokens: 3214, elapsed_s: 214, ok: true, error: "", in_chars: 4200, out_chars: 1800, preview_in: "brief…", preview_out: "{\"files\": 1}" },
      ],
    });
  }),
  http.get("*/api/v1/features", () => HttpResponse.json(features)),
  http.get("*/api/v1/seed", () => HttpResponse.json(seed)),
  http.get("*/api/v1/versions", () => HttpResponse.json(versions)),
  http.get("*/api/v1/versions/changelog", ({ request }) => {
    const version = new URL(request.url).searchParams.get("version") || "";
    const found = /^v?\d+\.\d+\.\d+$/.test(version);
    return HttpResponse.json({
      schema_version: 1,
      version,
      title: found ? version.replace(/^v/, "") : "",
      found,
      source: found ? "changelog" : "",
      markdown: found ? "### 新增\n- 样例条目\n  续行说明。\n\n### 变更\n- 调整条目" : "",
      truncated: false,
    });
  }),
  http.get("*/api/v1/knowledge", ({ request }) => HttpResponse.json(paginate(knowledge, new URL(request.url), "kind"))),
  http.get("*/api/v1/sources", () => HttpResponse.json(sources)),
  http.get("*/api/v1/ops", () => HttpResponse.json(ops)),
];
