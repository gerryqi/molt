"use client";

import { useState } from "react";
import { ROLE_NAMES, type ControlResponse, type RoleInfo, type RoleName, type Summary } from "@/lib/types";
import { formatAge, formatClock, formatNumber } from "@/lib/format";
import { useSummaryContext } from "@/lib/SummaryContext";
import { useI18n } from "@/i18n";
import { sendJson } from "@/lib/api";

type Translate = (key: string, params?: Record<string, string | number>) => string;

function labelOr(t: Translate, prefix: string, value: string): string {
  const key = `${prefix}.${value}`;
  const translated = t(key);
  return translated === key ? value : translated;
}

function VersionCard({ meta }: { meta: Summary["meta"] }) {
  const { t } = useI18n();
  const rows: { label: string; value: string; strong?: boolean; bad?: boolean }[] = [
    { label: t("overview.version.active"), value: meta.active_version || t("overview.version.none"), strong: true },
    { label: t("overview.version.previous"), value: meta.previous_version || t("overview.version.none") },
    { label: t("overview.version.pending"), value: meta.pending_version || t("overview.version.none") },
  ];
  if (meta.deploy_failed) {
    rows.push({ label: t("overview.version.deployFailed"), value: meta.deploy_failed, bad: true });
  }
  return (
    <section className="card">
      <h2 className="section-title">{t("overview.version.title")}</h2>
      <dl className="kv">
        {rows.map((row) => (
          <div className="kv-row" key={row.label}>
            <dt>{row.label}</dt>
            <dd className={row.bad ? "mono bad" : row.strong ? "mono strong" : "mono"}>{row.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function RoleCard({ role, info }: { role: RoleName; info: RoleInfo }) {
  const { t } = useI18n();
  const activity = info.activity;
  const heartbeat =
    info.heartbeat_age === null
      ? t("role.heartbeat.none")
      : t("role.heartbeat", { age: formatAge(info.heartbeat_age) });
  const phase = activity.phase ? labelOr(t, "phase", activity.phase) : "";
  return (
    <section className="card">
      <div className="role-head">
        <h3 className="role-name">{t(`role.${role}`)}</h3>
        <span className={info.online ? "badge badge-ok" : "badge badge-muted"}>
          {info.online ? t("role.online") : t("role.offline")}
        </span>
      </div>
      <p className="muted small">{heartbeat}</p>
      {activity.doing ? (
        <>
          <p className="activity-doing">{activity.doing}</p>
          {activity.detail ? <p className="muted small">{activity.detail}</p> : null}
          {phase ? (
            <p className="muted small">
              {t("role.activity.phase")}: {phase}
            </p>
          ) : null}
        </>
      ) : (
        <p className="muted small">{t("role.activity.none")}</p>
      )}
    </section>
  );
}

function CountsCard({ counts }: { counts: Summary["counts"] }) {
  const { t } = useI18n();
  const groups: { title: string; data: Record<string, number> }[] = [
    { title: t("overview.counts.requirements"), data: counts.requirements },
    { title: t("overview.counts.tasks"), data: counts.tasks },
  ];
  return (
    <section className="card">
      <h2 className="section-title">{t("overview.counts.title")}</h2>
      <div className="counts-grid">
        {groups.map((group) => (
          <div key={group.title}>
            <p className="counts-head">{group.title}</p>
            <div className="chip-row">
              {Object.entries(group.data).length === 0 ? (
                <span className="muted small">{t("overview.version.none")}</span>
              ) : (
                Object.entries(group.data)
                  .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
                  .map(([status, count]) => (
                    <span className="chip" key={status}>
                      <span className="chip-label">{labelOr(t, "status", status)}</span>
                      <span className="chip-num">{formatNumber(count)}</span>
                    </span>
                  ))
              )}
            </div>
          </div>
        ))}
        <div>
          <p className="counts-head">{t("overview.counts.knowledge")}</p>
          <p className="stat-num">{formatNumber(counts.knowledge)}</p>
        </div>
      </div>
    </section>
  );
}

function BudgetCard({ budget }: { budget: Summary["budget"] }) {
  const { t } = useI18n();
  if (!budget) return null;
  const llm = budget.llm;
  const failures = Object.entries(budget.failure_classes ?? {}).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const gates = Object.entries(budget.gates ?? {}).filter(([, v]) => v.ran > 0);
  const sources = Object.entries(budget.sources?.sources ?? {});
  return (
    <section className="card">
      <h2 className="section-title">{t("overview.budget.title")}</h2>
      <div className="counts-grid">
        <div>
          <p className="counts-head">{t("overview.budget.llm")}</p>
          <p className="stat-num">
            {formatNumber(llm.calls)} / {llm.max_calls > 0 ? formatNumber(llm.max_calls) : "∞"}
          </p>
          <p className="muted small">
            {t("overview.budget.remaining")}: {llm.remaining === null ? "∞" : formatNumber(llm.remaining)}
            {llm.exhausted ? ` · ${t("overview.budget.exhausted")}` : ""}
          </p>
          {typeof llm.tokens_used === "number" ? (
            <p className="muted small">
              {t("overview.budget.tokens")}: {formatNumber(llm.tokens_used)} /{" "}
              {llm.tokens_cap && llm.tokens_cap > 0 ? formatNumber(llm.tokens_cap) : "∞"}
            </p>
          ) : null}
          {llm.by_purpose && Object.keys(llm.by_purpose).length ? (
            <p className="muted small">
              {t("overview.budget.byPurpose")}:{" "}
              {Object.entries(llm.by_purpose)
                .map(([k, v]) => `${k} ${formatNumber(v.tokens)}`)
                .join(" · ")}
            </p>
          ) : null}
        </div>
        <div>
          <p className="counts-head">{t("overview.budget.failures")}</p>
          <div className="chip-row">
            {failures.length === 0 ? (
              <span className="muted small">{t("overview.version.none")}</span>
            ) : (
              failures.map(([cls, count]) => (
                <span className="chip" key={cls}>
                  <span className="chip-label">{labelOr(t, "failureClass", cls)}</span>
                  <span className="chip-num">{formatNumber(count)}</span>
                </span>
              ))
            )}
          </div>
        </div>
        <div>
          <p className="counts-head">{t("overview.gates.title")}</p>
          <p className="muted small">
            {gates.length === 0
              ? t("overview.version.none")
              : gates.map(([name, v]) => `${name} ${formatNumber(v.rejected)}/${formatNumber(v.ran)}`).join(" · ")}
          </p>
        </div>
        <div>
          <p className="counts-head">{t("overview.budget.sources")}</p>
          <div className="chip-row">
            {sources.length === 0 ? (
              <span className="muted small">{t("overview.version.none")}</span>
            ) : (
              sources.map(([name, info]) => (
                <span className={info.cooling_down || info.exhausted ? "badge badge-warn" : "chip"} key={name}>
                  <span className="chip-label">{name}</span>
                  <span className="chip-num">
                    {formatNumber(info.calls)}
                    {info.limit ? ` / ${formatNumber(info.limit)}` : ""}
                  </span>
                </span>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function EventsTable({ events }: { events: Summary["recent_events"] }) {
  const { t } = useI18n();
  return (
    <section className="card">
      <h2 className="section-title">{t("overview.events.title")}</h2>
      {events.length === 0 ? (
        <p className="muted small">{t("overview.events.empty")}</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("overview.events.col.id")}</th>
                <th>{t("overview.events.col.time")}</th>
                <th>{t("overview.events.col.actor")}</th>
                <th>{t("overview.events.col.action")}</th>
                <th>{t("overview.events.col.entity")}</th>
                <th>{t("overview.events.col.summary")}</th>
              </tr>
            </thead>
            <tbody>
              {events.map((event) => (
                <tr key={event.id}>
                  <td className="mono muted">{event.id}</td>
                  <td className="mono">{formatClock(event.ts)}</td>
                  <td>{event.actor}</td>
                  <td className="mono">{event.action}</td>
                  <td className="mono">{event.entity}</td>
                  <td className="summary-cell">{event.summary}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function Overview() {
  const { t } = useI18n();
  const { data } = useSummaryContext();
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState("");

  if (!data) {
    return <p className="muted">{t("error.loading")}</p>;
  }

  const control = async (action: "start" | "stop") => {
    if (busy) return;
    setBusy(action);
    setNotice("");
    setActionError("");
    try {
      const res = await sendJson<ControlResponse>("/api/v1/control", { action });
      setNotice(res.halted ? t("overview.control.stopped") : t("overview.control.started"));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const halted = Boolean(data.meta.halted);
  return (
    <>
      <div className="overview-head">
        <div>
          <h2 className="section-title overview-title">{t("overview.title")}</h2>
          {notice ? (
            <p className="notice notice-ok" role="status">
              {notice}
            </p>
          ) : null}
          {actionError ? (
            <p className="notice notice-bad" role="alert">
              {actionError}
            </p>
          ) : null}
        </div>
        <div className="chip-row">
          <button
            type="button"
            className="btn btn-primary"
            disabled={!halted || Boolean(busy)}
            onClick={() => control("start")}
          >
            {busy === "start" ? t("overview.control.starting") : t("overview.control.start")}
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={halted || Boolean(busy)}
            onClick={() => control("stop")}
          >
            {busy === "stop" ? t("overview.control.stopping") : t("overview.control.stop")}
          </button>
        </div>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        <VersionCard meta={data.meta} />
        <div className="md:col-span-2 grid gap-4 md:grid-cols-3">
          {ROLE_NAMES.map((role) => (
            <RoleCard key={role} role={role} info={data.roles[role]} />
          ))}
        </div>
      </div>
      <CountsCard counts={data.counts} />
      <BudgetCard budget={data.budget} />
      <EventsTable events={data.recent_events} />
    </>
  );
}
