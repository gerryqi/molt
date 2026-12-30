import { createServer } from "node:http";
import { existsSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const webDir = resolve(fileURLToPath(new URL("..", import.meta.url)));
const outDir = join(webDir, "out");
const fixturesDir = join(webDir, "src", "test", "fixtures");
const load = (name) => JSON.parse(readFileSync(join(fixturesDir, `${name}.json`), "utf8"));

const fixtures = {
  summary: load("summary"),
  requirements: load("requirements"),
  requirementDetail: load("requirement_detail"),
  tasks: load("tasks"),
  taskDetail: load("task_detail"),
  artifact: load("artifact"),
  events: load("events"),
  features: load("features"),
  seed: load("seed"),
  versions: load("versions"),
  knowledge: load("knowledge"),
  sources: load("sources"),
  ops: load("ops"),
  workshop: load("workshop"),
};

const PORT = Number(process.env.PORT || 4173);

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
  ".map": "application/json",
};

function sendJson(res, status, payload) {
  res.writeHead(status, { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" });
  res.end(JSON.stringify(payload));
}

function notFound(res) {
  sendJson(res, 404, { error: { code: "not_found", message: "unknown" } });
}

function paginate(payload, url, filterKey) {
  const limit = Number(url.searchParams.get("limit") ?? "15");
  const offset = Number(url.searchParams.get("offset") ?? "0");
  const wanted = filterKey ? url.searchParams.get(filterKey) : null;
  const filtered = wanted ? payload.items.filter((item) => item[filterKey] === wanted) : payload.items;
  const total = wanted ? filtered.length : (payload.total ?? payload.items.length);
  return { ...payload, total, limit, offset, items: filtered.slice(offset, offset + limit) };
}

function eventsPayload(url) {
  const limit = Number(url.searchParams.get("limit") ?? "40");
  const before = url.searchParams.get("before_id");
  const after = url.searchParams.get("after_id");
  const actor = url.searchParams.get("actor");
  const action = url.searchParams.get("action");
  const entity = url.searchParams.get("entity");
  let items = [...fixtures.events.items];
  if (actor) items = items.filter((item) => item.actor === actor);
  if (action) items = items.filter((item) => item.action === action);
  if (entity) items = items.filter((item) => item.entity.startsWith(entity));
  if (after) {
    const newer = items.filter((item) => item.id > Number(after)).slice(0, limit);
    return { ...fixtures.events, has_more: false, next_before_id: null, items: newer };
  }
  if (before) items = items.filter((item) => item.id < Number(before));
  const hasMore = items.length > limit;
  const page = items.slice(0, limit);
  return {
    ...fixtures.events,
    has_more: hasMore,
    next_before_id: hasMore ? page[page.length - 1].id : null,
    items: page,
  };
}

const authMe = {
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
    { id: 1, key: "workshop", route: "/workshop", label_zh: "工坊", label_en: "Workshop", sort_order: 1, enabled: true },
    { id: 2, key: "events", route: "/events", label_zh: "事件", label_en: "Events", sort_order: 2, enabled: true },
    { id: 11, key: "settings", route: "/settings", label_zh: "设置", label_en: "Settings", sort_order: 11, enabled: true },
    { id: 12, key: "ops", route: "/ops", label_zh: "运行状态", label_en: "Ops", sort_order: 12, enabled: true },
  ],
};

const novaPayload = {
  schema_version: 1,
  enabled: true,
  items: [
    {
      profile_id: "nova-demo-app",
      name: "Demo App",
      mode: "nova",
      status: "incubating",
      root: "D:/AI/nova/demo-app",
      pkg: "demo_app",
      goal: "命令行待办清单工具",
      created_at: "2026-12-29T08:00:00+00:00",
      created_by: "admin",
      requirements: { proposed: 2, deployed: 1 },
      open_tasks: 1,
      head: "ab12cd3",
      heartbeats: { scout: 120, steward: 300, artisan: null },
      last_event: "2026-12-29T08:20:00+00:00",
      today_llm: 42,
      llm_quota: 240,
      breaker: "",
    },
    {
      profile_id: "nova-indexer",
      name: "Indexer",
      mode: "nova",
      status: "paused",
      root: "D:/AI/nova/indexer",
      pkg: "indexer",
      goal: "倒排索引小工具",
      created_at: "2026-12-28T08:00:00+00:00",
      created_by: "admin",
      requirements: { failed: 3 },
      open_tasks: 0,
      head: "9f8e7d6",
      heartbeats: { scout: null, steward: null, artisan: null },
      last_event: "2026-12-29T06:00:00+00:00",
      today_llm: 241,
      llm_quota: 240,
      breaker: "quota: 今日 LLM 调用 241/240",
    },
    {
      profile_id: "nova-oldtool",
      name: "Old Tool",
      mode: "nova",
      status: "graduated",
      root: "D:/AI/nova/oldtool",
      pkg: "oldtool",
      goal: "已毕业的历史实例",
      created_at: "2026-12-20T08:00:00+00:00",
      created_by: "admin",
      requirements: { deployed: 4 },
      open_tasks: 0,
      head: "11aa22b",
      heartbeats: { scout: null, steward: null, artisan: null },
      last_event: "2026-12-26T08:00:00+00:00",
    },
  ],
};

const settingsPayload = {
  schema_version: 1,
  role: "admin",
  groups: [
    {
      id: "scheduling",
      label_zh: "调度设置",
      label_en: "Schedule",
      items: [
        { key: "scout.interval_seconds", kind: "int", value: 7200, default: 7200, env_value: null, source: "default", min: 60, max: 86400, module: "scout", label_zh: "Scout 轮询间隔（秒）", label_en: "Scout poll interval (seconds)", desc_zh: "每轮世界巡查的基准间隔", desc_en: "Base interval between world scans", updated_by: "", updated_at: "" },
        { key: "scout.idle_halt_seconds", kind: "int", value: 86400, default: 86400, env_value: null, source: "default", min: 3600, max: 604800, module: "scout", label_zh: "空闲停止阈值（秒）", label_en: "Idle halt threshold (seconds)", desc_zh: "世界长期无新条目时的停止阈值", desc_en: "Idle halt threshold", updated_by: "", updated_at: "" },
      ],
    },
    {
      id: "features",
      label_zh: "功能开关",
      label_en: "Feature switches",
      items: [
        { key: "scout.enabled", kind: "bool", value: true, default: true, env_value: null, source: "default", min: null, max: null, module: "scout", label_zh: "世界巡查（Scout）", label_en: "World scanning (Scout)", desc_zh: "关闭后暂停世界抓取", desc_en: "Pause world scanning", updated_by: "", updated_at: "" },
        { key: "chat_llm.enabled", kind: "bool", value: true, default: true, env_value: null, source: "default", min: null, max: null, module: "console_actions", label_zh: "管家对话调用 LLM", label_en: "Steward chat uses LLM", desc_zh: "关闭后走规则回复", desc_en: "Rule-based replies when off", updated_by: "", updated_at: "" },
      ],
    },
  ],
};

function handleApi(res, url, method = "GET") {
  const path = url.pathname;
  if (path === "/api/v1/settings" && method === "GET") return sendJson(res, 200, settingsPayload);
  if (path === "/api/v1/settings" && method === "PUT") return sendJson(res, 200, { ...settingsPayload, ok: true, changed: [{ key: "scout.interval_seconds", old: 7200, new: 3600 }] });
  if (path === "/api/v1/settings/reset") return sendJson(res, 200, { ...settingsPayload, ok: true, changed: [] });
  if (path === "/api/auth/me") return sendJson(res, 200, authMe);
  if (path === "/api/auth/login") return sendJson(res, 200, { ...authMe, ok: true });
  if (path === "/api/auth/logout") return sendJson(res, 200, { schema_version: 1, ok: true });
  if (path === "/api/auth/password") return sendJson(res, 200, { schema_version: 1, ok: true });
  if (path === "/api/v1/chat" && method === "GET") return sendJson(res, 200, { schema_version: 1, messages: [] });
  if (path === "/api/v1/chat" && method === "POST") {
    return sendJson(res, 200, {
      schema_version: 1,
      ok: true,
      reply: "已记录你的指令",
      req_id: "",
      messages: [
        { id: 1, ts: "2026-12-24T10:00:00+00:00", role: "user", username: "admin", content: "message", req_id: "" },
        { id: 2, ts: "2026-12-24T10:00:00+00:00", role: "steward", username: "steward", content: "已记录你的指令", req_id: "" },
      ],
    });
  }
  if (path === "/api/v1/control") return sendJson(res, 200, { schema_version: 1, ok: true, action: "stop", halted: true, reason: "operator_stop", since: "" });
  if (path === "/api/v1/feed" && method === "POST")
    return sendJson(res, 200, { schema_version: 1, ok: true, external_id: "operator:abc123def456", queue_depth: 2, title: "人工投料" });
  if (path === "/api/v1/seed" && method === "POST") {
    return sendJson(res, 200, {
      schema_version: 1,
      ok: true,
      seed_version: 2,
      sha256: "abc123",
      changed_sections: ["目标"],
      card: { action: "created", req_id: "REQ-TEST-seed", title: "seed card", status: "proposed" },
      task: { id: 99, req_id: "REQ-TEST-seed", status: "queued" },
      message: "种子已更新",
    });
  }
  if (path === "/api/v1/versions/rollback") {
    const version = url.searchParams.get("version") || fixtures.versions.items[1]?.name || "";
    return sendJson(res, 200, { schema_version: 1, ok: true, pending_version: version, previous_version: fixtures.versions.meta.active_version, snapshot: "" });
  }
  if (path === "/api/v1/admin/users") return sendJson(res, 200, { schema_version: 1, items: [authMe.user] });
  const adminUserMatch = path.match(/^\/api\/v1\/admin\/users\/\d+$/);
  if (adminUserMatch) return sendJson(res, 200, { schema_version: 1, ok: true, user: authMe.user });
  if (path === "/api/v1/admin/menus") return sendJson(res, 200, { schema_version: 1, items: authMe.menus });
  const adminMenuMatch = path.match(/^\/api\/v1\/admin\/menus\/\d+$/);
  if (adminMenuMatch) return sendJson(res, 200, { schema_version: 1, ok: true, menu: authMe.menus[0] });
  if (path === "/api/v1/workspaces") return sendJson(res, 200, fixtures.workshop);
  if (path === "/api/v1/summary") return sendJson(res, 200, fixtures.summary);
  if (path === "/api/v1/requirements") return sendJson(res, 200, paginate(fixtures.requirements, url, "status"));
  if (path.startsWith("/api/v1/requirements/")) {
    const reqId = decodeURIComponent(path.slice("/api/v1/requirements/".length));
    return fixtures.requirementDetail.requirement.req_id === reqId
      ? sendJson(res, 200, fixtures.requirementDetail)
      : notFound(res);
  }
  if (path === "/api/v1/tasks") return sendJson(res, 200, paginate(fixtures.tasks, url, "status"));
  const taskMatch = path.match(/^\/api\/v1\/tasks\/(\d+)$/);
  if (taskMatch) {
    return Number(taskMatch[1]) === fixtures.taskDetail.task.id
      ? sendJson(res, 200, fixtures.taskDetail)
      : notFound(res);
  }
  const artifactMatch = path.match(/^\/api\/v1\/tasks\/(\d+)\/artifacts\/([^/]+)$/);
  if (artifactMatch) {
    const name = decodeURIComponent(artifactMatch[2]);
    return name === fixtures.artifact.name ? sendJson(res, 200, fixtures.artifact) : notFound(res);
  }
  const taskTraceMatch = path.match(/^\/api\/v1\/tasks\/(\d+)\/trace$/);
  if (taskTraceMatch) {
    if (Number(taskTraceMatch[1]) !== fixtures.taskDetail.task.id) return notFound(res);
    return sendJson(res, 200, {
      schema_version: 1,
      task_id: Number(taskTraceMatch[1]),
      task: { id: fixtures.taskDetail.task.id, status: "merged", assignee: "artisan-1", attempts: 1 },
      requirement: { req_id: fixtures.taskDetail.requirement.req_id, title: fixtures.taskDetail.requirement.title, status: fixtures.taskDetail.requirement.status },
      items: [
        { id: 1, ts: "2026-12-29T03:03:00+00:00", kind: "llm", role: "artisan", task_id: Number(taskTraceMatch[1]), entity: null, purpose: "candidate_diff", model: "m", tokens: 3214, elapsed_s: 214, ok: true, error: "", in_chars: 4200, out_chars: 1800, preview_in: "brief…", preview_out: "{\"files\": 1}" },
      ],
    });
  }
  if (path === "/api/v1/role" || path === "/api/v1/role/log" || path === "/api/v1/role/trace") {
    const name = url.searchParams.get("name");
    if (!["scout", "steward", "artisan"].includes(name)) return notFound(res);
    if (path === "/api/v1/role") {
      return sendJson(res, 200, {
        schema_version: 1, role: name, pid: 4242, online: true, heartbeat_age: 2.5, heartbeat_threshold: 900,
        activity: { doing: "fetching sources", detail: "ok", phase: "fetching", task_id: null, req_id: "", since: "2026-12-29T03:00:00+00:00", age: 5 },
        restarts: 3, extras: { halted: false, halt_reason: "", idle_streak: 2, last_fresh_ts: "" },
        active_tasks: [], last_event: null, llm_today: { calls: 7, tokens: 4321 },
      });
    }
    if (path === "/api/v1/role/log") {
      return sendJson(res, 200, { schema_version: 1, role: name, size: 1024, text: "line one\nline two", shown: 2, truncated: false });
    }
    const traceItems = [
        { id: 3, ts: "2026-12-29T03:05:00+00:00", kind: "llm", role: name, task_id: 78, entity: null, purpose: "candidate_diff", model: "m", tokens: 3200, elapsed_s: 214.2, ok: false, error: "boom", in_chars: 1900, out_chars: 0, preview_in: "user…", preview_out: "" },
        { id: 2, ts: "2026-12-29T03:04:00+00:00", kind: "system", role: name, task_id: 78, entity: "task:78", purpose: "task_created", model: "", tokens: 0, elapsed_s: 0, ok: true, error: "", in_chars: 0, out_chars: 0, preview_in: "", preview_out: "{}" },
        { id: 1, ts: "2026-12-29T03:03:00+00:00", kind: "llm", role: name, task_id: null, entity: null, purpose: "planner", model: "m", tokens: 123, elapsed_s: 4.5, ok: true, error: "", in_chars: 1200, out_chars: 640, preview_in: "system…", preview_out: "{\"drafts\": 1}" },
      ];
      const wantedTask = url.searchParams.get("task");
      const items = wantedTask
        ? traceItems.filter((item) => item.task_id === Number(wantedTask) || item.entity === `task:${wantedTask}`)
        : traceItems;
      return sendJson(res, 200, { schema_version: 1, role: name, items, tasks: [{ id: 78, calls: 1 }] });
  }
  if (path === "/api/v1/events") return sendJson(res, 200, eventsPayload(url));
  if (path === "/api/v1/nova" && method === "GET") return sendJson(res, 200, novaPayload);
  if (path === "/api/v1/nova/seed" && method === "POST")
    return sendJson(res, 200, { schema_version: 1, ok: true, profile_id: "nova-my-tool", root: "D:/AI/nova/my-tool", head: "fff000", files: ["README.md"] });
  const novaGraduate = path.match(/^\/api\/v1\/nova\/([^/]+)\/graduate$/);
  if (novaGraduate && method === "POST")
    return sendJson(res, 200, { schema_version: 1, ok: true, profile_id: decodeURIComponent(novaGraduate[1]), status: "graduated", tag: "graduated-20261229-0830", acceptance_tail: "OK" });
  const novaStop = path.match(/^\/api\/v1\/nova\/([^/]+)\/stop$/);
  if (novaStop && method === "POST")
    return sendJson(res, 200, { schema_version: 1, ok: true, profile_id: decodeURIComponent(novaStop[1]), stop: true });
  const novaResume = path.match(/^\/api\/v1\/nova\/([^/]+)\/resume$/);
  if (novaResume && method === "POST")
    return sendJson(res, 200, { schema_version: 1, ok: true, profile_id: decodeURIComponent(novaResume[1]), status: "incubating" });
  const novaArchive = path.match(/^\/api\/v1\/nova\/([^/]+)\/archive$/);
  if (novaArchive && method === "POST")
    return sendJson(res, 200, { schema_version: 1, ok: true, profile_id: decodeURIComponent(novaArchive[1]), status: "archived" });
  if (path === "/api/v1/features") return sendJson(res, 200, fixtures.features);
  if (path === "/api/v1/seed") return sendJson(res, 200, fixtures.seed);
  if (path === "/api/v1/versions/changelog") {
    const version = url.searchParams.get("version") || "";
    const found = /^v?\d+\.\d+\.\d+$/.test(version);
    return sendJson(res, 200, {
      schema_version: 1,
      version,
      title: found ? version.replace(/^v/, "") : "",
      found,
      source: found ? "changelog" : "",
      markdown: found ? "### 新增\n- 样例条目\n  续行说明。\n\n### 变更\n- 调整条目" : "",
      truncated: false,
    });
  }
  if (path === "/api/v1/versions") return sendJson(res, 200, fixtures.versions);
  if (path === "/api/v1/knowledge") return sendJson(res, 200, paginate(fixtures.knowledge, url, "kind"));
  if (path === "/api/v1/sources") return sendJson(res, 200, fixtures.sources);
  if (path === "/api/v1/ops") return sendJson(res, 200, fixtures.ops);
  return notFound(res);
}

function sendFile(res, file) {
  const type = MIME[file.slice(file.lastIndexOf("."))] || "application/octet-stream";
  res.writeHead(200, { "content-type": type });
  res.end(readFileSync(file));
}

function serveStatic(res, pathname) {
  if (pathname.startsWith("/_next/")) {
    const asset = join(outDir, pathname);
    if (existsSync(asset) && statSync(asset).isFile()) return sendFile(res, asset);
  }
  const candidates = [
    join(outDir, pathname),
    join(outDir, `${pathname}.html`),
    join(outDir, pathname, "index.html"),
  ];
  for (const candidate of candidates) {
    if (existsSync(candidate) && statSync(candidate).isFile()) return sendFile(res, candidate);
  }
  const index = join(outDir, "index.html");
  if (existsSync(index)) return sendFile(res, index);
  res.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
  res.end("web/out not built");
}

const server = createServer((req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  if (url.pathname.startsWith("/api/")) return handleApi(res, url, req.method || "GET");
  return serveStatic(res, url.pathname === "/" ? "/index.html" : url.pathname);
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`stub server listening on http://127.0.0.1:${PORT} (static=web/out, fixtures=${fixturesDir})`);
});
