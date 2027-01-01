"use client";

import { useMemo, useState } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { useUrlParams } from "@/lib/useUrlParams";
import { formatDateTime, prettyDetails } from "@/lib/format";
import type { ArtifactResponse, TasksResponse, TaskDetailResponse, TaskTraceResponse, TraceItem } from "@/lib/types";
import { Card, Empty, Notice, Pager, StatusBadge } from "./ui";

const PAGE_SIZE = 15;

export function TasksView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const [params, update] = useUrlParams();
  const status = params.get("status") ?? "";
  const reqFilter = params.get("req") ?? "";
  const offset = Math.max(0, Number(params.get("offset") ?? "0") || 0);
  const taskId = params.get("task") ?? "";
  const [reqDraft, setReqDraft] = useState("");
  const [artifactName, setArtifactName] = useState<string | null>(null);

  const listPath = useMemo(() => {
    const search = new URLSearchParams();
    search.set("limit", String(PAGE_SIZE));
    search.set("offset", String(offset));
    if (status) search.set("status", status);
    if (reqFilter) search.set("req_id", reqFilter);
    if (workspace) search.set("workspace", workspace);
    return `/api/v1/tasks?${search.toString()}`;
  }, [status, reqFilter, offset, workspace]);
  const listing = useApi<TasksResponse>(listPath);
  const detail = useApi<TaskDetailResponse>(taskId ? `/api/v1/tasks/${taskId}` : null);
  const artifact = useApi<ArtifactResponse>(
    taskId && artifactName ? `/api/v1/tasks/${taskId}/artifacts/${encodeURIComponent(artifactName)}` : null,
  );
  const data = listing.data;

  return (
    <>
      <Card
        title={t("tasks.title")}
        right={
          <button type="button" className="btn" onClick={listing.reload}>
            {t("common.refresh")}
          </button>
        }
      >
        <div className="toolbar">
          <div className="chip-row">
            <button
              type="button"
              className={status === "" ? "filter-chip active" : "filter-chip"}
              onClick={() => update({ status: null, offset: null })}
            >
              {t("common.all")}
            </button>
            {(data?.statuses ?? []).map((item) => (
              <button
                key={item.status}
                type="button"
                className={status === item.status ? "filter-chip active" : "filter-chip"}
                onClick={() => update({ status: item.status, offset: null })}
              >
                {t(`status.${item.status}`) === `status.${item.status}` ? item.status : t(`status.${item.status}`)} {item.count}
              </button>
            ))}
          </div>
          <form
            className="inline-form"
            onSubmit={(event) => {
              event.preventDefault();
              update({ req: reqDraft || null, offset: null });
            }}
          >
            <input
              className="input"
              placeholder={t("tasks.filter.reqPlaceholder")}
              value={reqDraft}
              onChange={(event) => setReqDraft(event.target.value)}
            />
            <button type="submit" className="btn">
              {t("common.search")}
            </button>
            {reqFilter ? (
              <button type="button" className="btn" onClick={() => update({ req: null, offset: null })}>
                {t("common.reset")}
              </button>
            ) : null}
          </form>
        </div>

        {listing.error ? <Notice text={listing.error} /> : null}
        {listing.loading && !data ? (
          <Empty text={t("common.loading")} />
        ) : !data || data.items.length === 0 ? (
          <Empty text={t("tasks.empty")} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("tasks.col.id")}</th>
                  <th>{t("tasks.col.req")}</th>
                  <th>{t("tasks.col.title")}</th>
                  <th>{t("tasks.col.status")}</th>
                  <th>{t("tasks.col.assignee")}</th>
                  <th>{t("tasks.col.attempts")}</th>
                  <th>{t("tasks.col.artifacts")}</th>
                  <th>{t("tasks.col.updated")}</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => {
                          setArtifactName(null);
                          update({ task: item.id });
                        }}
                      >
                        {item.id}
                      </button>
                    </td>
                    <td className="mono small">
                      <a href={`/requirements?req=${encodeURIComponent(item.req_id)}`}>{item.req_id}</a>
                    </td>
                    <td>{item.title}</td>
                    <td>
                      <StatusBadge status={item.status} prefix="status" />
                    </td>
                    <td className="small">{item.assignee || "—"}</td>
                    <td>{item.attempts}</td>
                    <td>{item.artifact_count}</td>
                    <td className="mono small">{formatDateTime(item.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data ? (
          <Pager
            total={data.total}
            limit={data.limit}
            offset={data.offset}
            onChange={(next) => update({ offset: next || null })}
          />
        ) : null}
      </Card>

      {taskId ? (
        <Card
          title={`${t("tasks.detail.title")} · #${taskId}`}
          right={
            <button
              type="button"
              className="btn"
              onClick={() => {
                setArtifactName(null);
                update({ task: null });
              }}
            >
              {t("common.close")}
            </button>
          }
        >
          {detail.error ? <Notice text={detail.error} /> : null}
          {detail.loading && !detail.data ? <Empty text={t("common.loading")} /> : null}
          {detail.data ? (
            <div className="detail-grid">
              <dl className="kv">
                <div className="kv-row">
                  <dt>{t("tasks.col.status")}</dt>
                  <dd>
                    <StatusBadge status={detail.data.task.status} prefix="status" />
                  </dd>
                </div>
                <div className="kv-row">
                  <dt>{t("tasks.detail.requirement")}</dt>
                  <dd className="mono small">
                    <a href={`/requirements?req=${encodeURIComponent(detail.data.requirement.req_id)}`}>
                      {detail.data.requirement.req_id}
                    </a>
                  </dd>
                </div>
                <div className="kv-row">
                  <dt>{t("tasks.col.assignee")}</dt>
                  <dd>{detail.data.task.assignee || "—"}</dd>
                </div>
                <div className="kv-row">
                  <dt>{t("tasks.col.attempts")}</dt>
                  <dd>{detail.data.task.attempts}</dd>
                </div>
                <div className="kv-row">
                  <dt>{t("tasks.detail.branch")}</dt>
                  <dd className="mono small">{detail.data.task.branch || "—"}</dd>
                </div>
                <div className="kv-row">
                  <dt>{t("tasks.detail.failureClass")}</dt>
                  <dd className="mono small">{detail.data.task.failure_class || "—"}</dd>
                </div>
                <div className="kv-row">
                  <dt>{t("tasks.detail.updated")}</dt>
                  <dd className="mono small">{formatDateTime(detail.data.task.updated_at)}</dd>
                </div>
              </dl>
              <div>
                <h3 className="sub-title">{t("tasks.detail.verdict")}</h3>
                <p className="prewrap small">{detail.data.task.verdict || "—"}</p>
                <h3 className="sub-title">{t("tasks.detail.result")}</h3>
                <p className="prewrap small">{detail.data.task.result_summary || "—"}</p>
                <h3 className="sub-title">{t("tasks.detail.instructions")}</h3>
                <pre className="code">{detail.data.task.instructions || "—"}</pre>
              </div>
              <div>
                <h3 className="sub-title">{t("tasks.detail.artifacts")}</h3>
                {detail.data.artifacts.length ? (
                  <>
                    <div className="chip-row">
                      {detail.data.artifacts.map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          className={artifactName === item.name ? "filter-chip active" : "filter-chip"}
                          disabled={!item.exists}
                          onClick={() => setArtifactName(item.name)}
                        >
                          {item.name} <span className="mono muted">{item.kind}</span>
                        </button>
                      ))}
                    </div>
                    {artifact.error ? <Notice text={artifact.error} /> : null}
                    {artifact.loading ? <Empty text={t("common.loading")} /> : null}
                    {artifact.data ? (
                      <>
                        <p className="muted small mono">
                          {artifact.data.name} · {artifact.data.bytes} B
                          {artifact.data.sha256 ? ` · sha256 ${artifact.data.sha256.slice(0, 12)}…` : ""}
                        </p>
                        <pre className="code">{artifact.data.content}</pre>
                        {artifact.data.truncated ? <p className="muted small">{t("common.truncated")}</p> : null}
                      </>
                    ) : (
                      <Empty text={t("tasks.artifact.empty")} />
                    )}
                  </>
                ) : (
                  <Empty text={t("tasks.detail.noArtifacts")} />
                )}
              </div>
              <div>
                <h3 className="sub-title">{t("tasks.detail.gates")}</h3>
                {detail.data.gates?.length ? (
                  <ul className="plain-list">
                    {detail.data.gates.map((gate, index) => (
                      <li key={`${gate.action}-${index}`} className="small">
                        <span className="mono muted">{formatDateTime(gate.ts)}</span> ·{" "}
                        <span className="mono">{gate.action}</span> ·{" "}
                        <span className={gate.ok === false ? "badge badge-bad" : "badge badge-ok"}>
                          {gate.ok === null ? t("tasks.gate.skipped") : gate.ok ? t("tasks.gate.ok") : t("tasks.gate.rejected")}
                        </span>
                        {gate.summary ? <span className="muted"> · {gate.summary}</span> : null}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty text={t("tasks.detail.noGates")} />
                )}
              </div>
              <div>
                <h3 className="sub-title">{t("tasks.detail.events")}</h3>
                {detail.data.events.length ? (
                  <ul className="plain-list">
                    {detail.data.events.map((event) => (
                      <li key={event.id} className="small">
                        <span className="mono muted">{formatDateTime(event.ts)}</span> · {event.actor} ·{" "}
                        <span className="mono">{event.action}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty text={t("tasks.detail.noEvents")} />
                )}
              </div>
              <TaskProcess taskId={Number(taskId)} />
            </div>
          ) : null}
        </Card>
      ) : null}
    </>
  );
}

function TaskProcess({ taskId }: { taskId: number }) {
  const { t } = useI18n();
  const trace = useApi<TaskTraceResponse>(`/api/v1/tasks/${taskId}/trace`);
  const [openId, setOpenId] = useState<number | null>(null);
  const items = [...(trace.data?.items ?? [])].sort((a, b) => a.ts.localeCompare(b.ts));
  return (
    <div>
      <h3 className="sub-title">{t("tasks.detail.trace")}</h3>
      {trace.error ? <Notice text={trace.error} /> : null}
      {!trace.data || items.length === 0 ? (
        <Empty text={trace.loading ? t("common.loading") : t("tasks.detail.trace.empty")} />
      ) : (
        items.map((item: TraceItem) => {
          const open = openId === item.id;
          const pKey = `roles.trace.purpose.${item.purpose}`;
          const translated = t(pKey);
          const label = item.kind === "system" ? item.purpose : translated === pKey ? item.purpose : translated;
          return (
            <div
              className={`trace-row ${item.kind === "system" ? "system" : ""} ${!item.ok ? "fail" : ""}`}
              key={`${item.id}`}
            >
              <span className="trace-kind">{item.kind === "system" ? "⚙" : !item.ok ? "⛔" : "🔧"}</span>
              <span style={{ minWidth: 0 }}>
                <span className="trace-who">{label}</span>
                {item.kind === "system" ? item.entity ?? "" : `${item.in_chars} → ${item.out_chars} chars`}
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
        })
      )}
    </div>
  );
}
