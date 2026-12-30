"use client";

import { useMemo, useState } from "react";
import { useI18n } from "@/i18n";
import { useSummaryContext } from "@/lib/SummaryContext";
import { useApi } from "@/lib/useApi";
import { useUrlParams } from "@/lib/useUrlParams";
import { formatAge, formatBytes, formatDateTime, prettyDetails } from "@/lib/format";
import type {
  EventsResponse,
  RoleDetailResponse,
  RoleLogResponse,
  RoleTraceResponse,
  TraceItem,
  TasksResponse,
} from "@/lib/types";
import { ROLE_NAMES } from "@/lib/types";
import { Card, Empty, Notice, StatusBadge } from "./ui";

const TABS = ["overview", "trace", "work", "log"] as const;
type Tab = (typeof TABS)[number];

const PHASE_ICON: Record<string, string> = { llm: "🧠", fetching: "📡", filter: "🧹", waiting: "⏳" };

function traceIcon(item: TraceItem): string {
  if (item.kind === "system") return "⚙";
  if (!item.ok) return "⛔";
  return PHASE_ICON[item.purpose] ?? "🔧";
}

function purposeLabel(t: (key: string, vars?: Record<string, string | number>) => string, purpose: string): string {
  if (!purpose) return "llm";
  const key = `roles.trace.purpose.${purpose}`;
  return t(key) === key ? purpose : t(key);
}

export function RolesView({ workspace }: { workspace?: string } = {}) {
  const [params, update] = useUrlParams();
  const role = (params.get("role") ?? "") as (typeof ROLE_NAMES)[number] | "";
  if (role && (ROLE_NAMES as string[]).includes(role)) {
    return <RoleDetail role={role} workspace={workspace} />;
  }
  return <RoleList onOpen={(next) => update({ role: next })} workspace={workspace} />;
}

function wsQuery(workspace?: string): string {
  return workspace && workspace !== "self" ? `&workspace=${encodeURIComponent(workspace)}` : "";
}

function RoleList({ onOpen, workspace }: { onOpen: (role: string) => void; workspace?: string }) {
  const { t } = useI18n();
  const ctx = useSummaryContext();
  const scoped = useApi<typeof ctx.data>(
    workspace && workspace !== "self" ? `/api/v1/summary?workspace=${encodeURIComponent(workspace)}` : null,
  );
  const data = workspace && workspace !== "self" ? scoped.data : ctx.data;
  if (!data) {
    return <Empty text={t("error.loading")} />;
  }
  const phaseLabel = (phase: string) => {
    if (!phase) return "";
    const key = `phase.${phase}`;
    return t(key) === key ? phase : t(key);
  };
  return (
    <>
      <Card title={t("roles.title")} right={<span className="muted small">{t("roles.note")}</span>}>
        <div className="grid gap-4 md:grid-cols-3">
          {ROLE_NAMES.map((role) => {
            const info = data.roles[role];
            const activity = info.activity;
            return (
              <section className="card inner-card" key={role}>
                <div className="role-head">
                  <h3 className="role-name">
                    <button type="button" className="link-btn" onClick={() => onOpen(role)}>
                      {t(`role.${role}`)}
                    </button>
                  </h3>
                  <span className={info.online ? "badge badge-ok" : "badge badge-muted"}>
                    {info.online ? t("role.online") : t("role.offline")}
                  </span>
                </div>
                <dl className="kv">
                  <div className="kv-row">
                    <dt>{t("roles.heartbeat")}</dt>
                    <dd className="mono">
                      {info.heartbeat_age === null
                        ? t("role.heartbeat.none")
                        : t("role.heartbeat", { age: formatAge(info.heartbeat_age) })}
                    </dd>
                  </div>
                  <div className="kv-row">
                    <dt>{t("roles.lastActivity")}</dt>
                    <dd className="mono">{activity.age === null ? "—" : formatAge(activity.age)}</dd>
                  </div>
                  <div className="kv-row">
                    <dt>{t("role.activity.phase")}</dt>
                    <dd>{phaseLabel(activity.phase) || "—"}</dd>
                  </div>
                </dl>
                <h4 className="sub-title">{t("roles.currentDoing")}</h4>
                <p className="prewrap">{activity.doing || t("role.activity.none")}</p>
                {activity.detail ? (
                  <>
                    <h4 className="sub-title">{t("roles.activityDetail")}</h4>
                    <p className="prewrap small muted">{activity.detail}</p>
                  </>
                ) : null}
                <p style={{ textAlign: "right" }}>
                  <button type="button" className="link-btn" onClick={() => onOpen(role)}>
                    {t("roles.detail.enter")}
                  </button>
                </p>
              </section>
            );
          })}
        </div>
      </Card>
    </>
  );
}

function RoleDetail({ role, workspace }: { role: string; workspace?: string }) {
  const { t } = useI18n();
  const [params, update] = useUrlParams();
  const tab = (TABS.includes(params.get("rtab") as Tab) ? params.get("rtab") : "trace") as Tab;
  const detail = useApi<RoleDetailResponse>(`/api/v1/role?name=${encodeURIComponent(role)}${wsQuery(workspace)}`);
  const activity = detail.data?.activity ?? null;
  const phase = activity?.phase ?? "";
  const phaseKey = `phase.${phase}`;
  const phaseLabel = phase ? (t(phaseKey) === phaseKey ? phase : t(phaseKey)) : "";
  const back = () => update({ role: null, rtab: null, task: null });
  const goTab = (next: Tab) => update({ rtab: next });

  return (
    <>
      <Card>
        <div className="role-detail-head">
          <div className="role-detail-top">
            <button type="button" className="link-btn" onClick={back}>
              {t("roles.back")}
            </button>
            <h2 style={{ margin: 0 }}>{t(`role.${role}`)}</h2>
            <span className={detail.data?.online ? "badge badge-ok" : "badge badge-muted"}>
              {detail.data?.online ? t("role.online") : t("role.offline")}
            </span>
            {phaseLabel ? <span className="badge badge-warn">{phaseLabel}</span> : null}
            {detail.data?.extras.halted ? <span className="badge badge-bad">{t("roles.detail.halted")}</span> : null}
            <code className="mono small">pid {detail.data?.pid ?? "—"}</code>
            <span style={{ marginLeft: "auto" }}>
              <button type="button" className="btn" onClick={detail.reload}>
                {t("common.refresh")}
              </button>
            </span>
          </div>
          <p style={{ margin: 0 }}>{activity?.doing || t("role.activity.none")}</p>
          {activity?.detail ? <p className="prewrap small muted" style={{ margin: 0 }}>{activity.detail}</p> : null}
        </div>
        <div className="role-vitals">
          <div className="card inner-card role-vital">
            <div className="role-vital-label">{t("roles.vital.heartbeat")}</div>
            <div className="role-vital-value">
              {detail.data?.heartbeat_age == null ? "—" : formatAge(detail.data.heartbeat_age)}
            </div>
            <div className="role-vital-sub">
              {t("roles.vital.threshold", { age: String(detail.data?.heartbeat_threshold ?? "—") })}
            </div>
          </div>
          <div className="card inner-card role-vital">
            <div className="role-vital-label">{t("roles.vital.activity")}</div>
            <div className="role-vital-value">{activity?.age == null ? "—" : formatAge(activity.age)}</div>
            <div className="role-vital-sub">{activity?.since ? formatDateTime(activity.since) : ""}</div>
          </div>
          <div className="card inner-card role-vital">
            <div className="role-vital-label">{t("roles.vital.restarts")}</div>
            <div className="role-vital-value">{detail.data?.restarts ?? "—"}</div>
            <div className="role-vital-sub">{t("roles.vital.restartsSub")}</div>
          </div>
          {role === "scout" ? (
            <div className="card inner-card role-vital">
              <div className="role-vital-label">{t("roles.vital.idle")}</div>
              <div className="role-vital-value">{detail.data?.extras.idle_streak ?? 0}</div>
              <div className="role-vital-sub">
                {detail.data?.extras.last_fresh_ts ? formatDateTime(detail.data.extras.last_fresh_ts) : ""}
              </div>
            </div>
          ) : (
            <div className="card inner-card role-vital">
              <div className="role-vital-label">{t("roles.vital.work")}</div>
              <div className="role-vital-value">{(detail.data?.active_tasks ?? []).length}</div>
              <div className="role-vital-sub">{t("roles.vital.llmToday", { n: detail.data?.llm_today?.calls ?? 0, tokens: detail.data?.llm_today?.tokens ?? 0 })}</div>
            </div>
          )}
        </div>
        <div className="role-tabs" role="tablist">
          {TABS.map((key) => (
            <button
              type="button"
              role="tab"
              aria-selected={key === tab}
              key={key}
              className={key === tab ? "role-tab active" : "role-tab"}
              onClick={() => goTab(key)}
            >
              {t(`roles.tab.${key}`)}
            </button>
          ))}
        </div>
      </Card>
      {detail.error ? <Notice text={detail.error} /> : null}
      {tab === "overview" ? <RoleOverview role={role} detail={detail} /> : null}
      {tab === "trace" ? <RoleTrace role={role} workspace={workspace} /> : null}
      {tab === "work" ? <RoleWork role={role} workspace={workspace} /> : null}
      {tab === "log" ? <RoleLog role={role} workspace={workspace} /> : null}
    </>
  );
}

function RoleOverview({ role, detail }: { role: string; detail: { data: RoleDetailResponse | null } }) {
  const { t } = useI18n();
  const d = detail.data;
  if (!d) return <Empty text={t("common.loading")} />;
  const rows: [string, string][] = [
    [t("roles.vital.heartbeat"), d.heartbeat_age == null ? t("role.heartbeat.none") : formatAge(d.heartbeat_age)],
    [t("roles.vital.restarts"), String(d.restarts)],
    [t("roles.llmToday"), `${d.llm_today.calls} × · ${d.llm_today.tokens} tok`],
    [t("roles.detail.halted"), d.extras.halted ? d.extras.halt_reason || t("common.yes") : t("common.no")],
    [t("roles.detail.lastEvent"), d.last_event ? `${d.last_event.action} · ${d.last_event.entity} · ${formatDateTime(d.last_event.ts)}` : "—"],
  ];
  if (role === "scout") {
    rows.push([t("roles.vital.idle"), String(d.extras.idle_streak ?? 0)]);
  }
  return (
    <Card title={t("roles.tab.overview")}>
      <dl className="kv">
        {rows.map(([k, v]) => (
          <div className="kv-row" key={k}>
            <dt>{k}</dt>
            <dd className="mono small">{v}</dd>
          </div>
        ))}
      </dl>
      {d.activity?.detail ? (
        <>
          <h3 className="sub-title">{t("roles.activityDetail")}</h3>
          <p className="prewrap small muted">{d.activity.detail}</p>
        </>
      ) : null}
    </Card>
  );
}

function RoleTrace({ role, workspace }: { role: string; workspace?: string }) {
  const { t } = useI18n();
  const [params, update] = useUrlParams();
  const taskFilter = params.get("task") ?? "";
  const trace = useApi<RoleTraceResponse>(
    `/api/v1/role/trace?name=${encodeURIComponent(role)}&limit=60${wsQuery(workspace)}${
      taskFilter ? `&task=${encodeURIComponent(taskFilter)}` : ""
    }`,
  );
  const [openId, setOpenId] = useState<number | null>(null);
  const groups = useMemo(() => groupTrace(trace.data?.items ?? []), [trace.data]);
  const facets = trace.data?.tasks ?? [];
  if (trace.error) return <Notice text={trace.error} />;
  if (trace.loading && !trace.data) return <Card title={t("roles.tab.trace")}><Empty text={t("common.loading")} /></Card>;
  return (
    <Card
      title={t("roles.tab.trace")}
      right={
        <button type="button" className="btn" onClick={trace.reload}>
          {t("common.refresh")}
        </button>
      }
    >
      {facets.length > 0 ? (
        <div className="chip-row" style={{ marginBottom: 8 }}>
          <button
            type="button"
            className={taskFilter ? "filter-chip" : "filter-chip active"}
            onClick={() => update({ task: null })}
          >
            {t("common.all")}
          </button>
          {facets.map((facet) => (
            <button
              type="button"
              key={facet.id}
              className={taskFilter === String(facet.id) ? "filter-chip active" : "filter-chip"}
              onClick={() => update({ task: String(facet.id) })}
            >
              {t("roles.trace.group.task", { id: facet.id })} · {facet.calls}
            </button>
          ))}
        </div>
      ) : null}
      {!trace.data || trace.data.items.length === 0 ? (
        <Empty text={t("roles.trace.empty")} />
      ) : (
        groups.map((group) => (
          <div className="trace-group" key={`${group.taskId ?? "flow"}-${group.items[0]?.id}`}>
            <div className="trace-round">
              ◇ {group.taskId != null ? t("roles.trace.group.task", { id: group.taskId }) : t("roles.trace.group.flow")}
            </div>
            {group.items.map((item) => {
              const open = openId === item.id;
              return (
                <div className={`trace-row ${item.kind === "system" ? "system" : ""} ${!item.ok ? "fail" : ""}`} key={`${item.id}`}>
                  <span className="trace-kind">{traceIcon(item)}</span>
                  <span style={{ minWidth: 0 }}>
                    <span className="trace-who">
                      {item.kind === "system" ? t("roles.trace.system") : purposeLabel(t, item.purpose)}
                    </span>
                    {item.kind === "llm"
                      ? `${item.in_chars} → ${item.out_chars} chars`
                      : item.entity ?? item.purpose}
                    <button
                      type="button"
                      className="link-btn small"
                      style={{ marginLeft: 8 }}
                      onClick={() => setOpenId(open ? null : item.id)}
                    >
                      {open ? t("common.collapse") : t("common.expand")}
                    </button>
                    {item.error ? <div className="trace-preview">{item.error}</div> : null}
                    {open ? (
                      <pre className="code" style={{ marginTop: 6 }}>
                        {item.kind === "llm"
                          ? `in: ${item.preview_in}\n\nout: ${item.preview_out || "—"}`
                          : prettyDetails(item.preview_out) || "—"}
                      </pre>
                    ) : null}
                  </span>
                  <span className="trace-meta">
                    {item.kind === "llm" && item.tokens ? <span className="mono">{item.tokens} tok</span> : null}
                    {item.kind === "llm" && item.elapsed_s ? <span className="mono">{item.elapsed_s}s</span> : null}
                    <span className="mono">{formatDateTime(item.ts)}</span>
                    <span className={item.ok ? "badge badge-ok" : "badge badge-bad"}>
                      {item.ok ? t("common.ok") : t("common.failed")}
                    </span>
                  </span>
                </div>
              );
            })}
          </div>
        ))
      )}
    </Card>
  );
}

function groupTrace(items: TraceItem[]): { taskId: number | null; items: TraceItem[] }[] {
  const groups: { key: string; taskId: number | null; items: TraceItem[] }[] = [];
  for (const item of items) {
    const key = item.task_id != null ? `task:${item.task_id}` : "flow";
    const last = groups[groups.length - 1];
    if (last && last.key === key) {
      last.items.push(item);
    } else {
      groups.push({ key, taskId: item.task_id ?? null, items: [item] });
    }
  }
  return groups;
}

function RoleWork({ role, workspace }: { role: string; workspace?: string }) {
  const { t } = useI18n();
  const tasks = useApi<TasksResponse>(
    `/api/v1/tasks?role=${encodeURIComponent(role)}&limit=20${wsQuery(workspace)}`,
  );
  const cycles = useApi<EventsResponse>(
    role === "scout" ? `/api/v1/events?actor=scout&action=cycle_done&limit=10${wsQuery(workspace)}` : null,
  );
  return (
    <>
      <Card title={t("roles.work.tasksTitle")}>
        {tasks.error ? <Notice text={tasks.error} /> : null}
        {!tasks.data || tasks.data.items.length === 0 ? (
          <Empty text={t("roles.work.empty")} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("tasks.col.id")}</th>
                  <th>{t("tasks.col.req")}</th>
                  <th>{t("tasks.col.title")}</th>
                  <th>{t("tasks.col.status")}</th>
                  <th>{t("tasks.col.updated")}</th>
                </tr>
              </thead>
              <tbody>
                {tasks.data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">
                      <a href={`/tasks?task=${item.id}`}>{item.id}</a>
                    </td>
                    <td className="mono small">{item.req_id}</td>
                    <td>{item.title}</td>
                    <td>
                      <StatusBadge status={item.status} prefix="status" />
                    </td>
                    <td className="mono small">{formatDateTime(item.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {role === "scout" ? (
        <Card title={t("roles.work.cyclesTitle")}>
          {cycles.error ? <Notice text={cycles.error} /> : null}
          {!cycles.data || cycles.data.items.length === 0 ? (
            <Empty text={t("roles.work.empty")} />
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>{t("events.col.time")}</th>
                    <th>{t("roles.work.fetched")}</th>
                    <th>{t("roles.work.fresh")}</th>
                    <th>{t("roles.work.written")}</th>
                    <th>{t("roles.work.llm")}</th>
                    <th>details</th>
                  </tr>
                </thead>
                <tbody>
                  {cycles.data.items.map((event) => {
                    let parsed: Record<string, unknown> = {};
                    try {
                      parsed = JSON.parse(event.details || "{}");
                    } catch {
                      parsed = {};
                    }
                    return (
                      <tr key={event.id}>
                        <td className="mono small">{formatDateTime(event.ts)}</td>
                        <td>{String(parsed.fetched ?? "—")}</td>
                        <td>{String(parsed.fresh ?? "—")}</td>
                        <td>{String(parsed.written ?? "—")}</td>
                        <td>{parsed.llm_called ? t("common.yes") : t("common.no")}</td>
                        <td className="small muted mono" style={{ maxWidth: 360, overflowWrap: "anywhere" }}>
                          {typeof parsed.per_source === "object" && parsed.per_source
                            ? Object.entries(parsed.per_source as Record<string, Record<string, number>>)
                                .map(([source, v]) => `${source} ${v.count ?? 0}${v.errors ? ` E${v.errors}` : ""}${v.throttled ? ` T${v.throttled}` : ""}`)
                                .join(" · ")
                            : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : null}
    </>
  );
}

function RoleLog({ role, workspace }: { role: string; workspace?: string }) {
  const { t } = useI18n();
  const log = useApi<RoleLogResponse>(
    `/api/v1/role/log?name=${encodeURIComponent(role)}&lines=300${wsQuery(workspace)}`,
  );
  return (
    <Card
      title={workspace && workspace !== "self" ? t("roles.log.titleInstance") : t("roles.log.title")}
      right={
        <span className="muted small">
          {log.data ? t("roles.log.meta", { lines: log.data.shown, size: formatBytes(log.data.size) }) : ""}
          {log.data?.truncated ? ` ${t("roles.log.truncated")}` : ""}
          <button type="button" className="btn" style={{ marginLeft: 8 }} onClick={log.reload}>
            {t("roles.log.refresh")}
          </button>
        </span>
      }
    >
      {log.error ? <Notice text={log.error} /> : null}
      {log.loading && !log.data ? <Empty text={t("common.loading")} /> : null}
      {log.data && !log.data.text ? <Empty text={t("roles.log.none")} /> : null}
      {log.data?.text ? <pre className="code log-view">{log.data.text}</pre> : null}
    </Card>
  );
}
