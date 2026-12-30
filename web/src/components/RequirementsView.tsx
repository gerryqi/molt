"use client";

import { useEffect, useMemo, useState } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { useUrlParams } from "@/lib/useUrlParams";
import { formatDateTime } from "@/lib/format";
import type { RequirementDetailResponse, RequirementsResponse } from "@/lib/types";
import { Card, Empty, Notice, Pager, StatusBadge } from "./ui";

const PAGE_SIZE = 15;

export function RequirementsView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const [params, update] = useUrlParams();
  const status = params.get("status") ?? "";
  const priority = params.get("priority") ?? "";
  const q = params.get("q") ?? "";
  const reqId = params.get("req") ?? "";
  const offset = Math.max(0, Number(params.get("offset") ?? "0") || 0);
  const [searchDraft, setSearchDraft] = useState("");

  const listPath = useMemo(() => {
    const search = new URLSearchParams();
    search.set("limit", String(PAGE_SIZE));
    search.set("offset", String(offset));
    if (status) search.set("status", status);
    if (priority) search.set("priority", priority);
    if (q) search.set("q", q);
    if (workspace) search.set("workspace", workspace);
    return `/api/v1/requirements?${search.toString()}`;
  }, [status, priority, q, offset, workspace]);
  const listing = useApi<RequirementsResponse>(listPath);
  const detail = useApi<RequirementDetailResponse>(reqId ? `/api/v1/requirements/${encodeURIComponent(reqId)}` : null);

  useEffect(() => {
    if (!reqId) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") update({ req: null });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [reqId, update]);

  const data = listing.data;
  return (
    <>
      <Card
        title={t("requirements.title")}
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
          <select
            className="select"
            value={priority}
            aria-label={t("requirements.filter.priority")}
            onChange={(event) => update({ priority: event.target.value || null, offset: null })}
          >
            <option value="">{t("common.all")} ({t("requirements.filter.priority")})</option>
            <option value="high">{t("requirements.priority.high")}</option>
            <option value="medium">{t("requirements.priority.medium")}</option>
            <option value="low">{t("requirements.priority.low")}</option>
          </select>
          <form
            className="inline-form"
            onSubmit={(event) => {
              event.preventDefault();
              update({ q: searchDraft || null, offset: null });
            }}
          >
            <input
              className="input"
              placeholder={t("requirements.searchPlaceholder")}
              value={searchDraft}
              onChange={(event) => setSearchDraft(event.target.value)}
            />
            <button type="submit" className="btn">
              {t("common.search")}
            </button>
          </form>
        </div>

        {listing.error ? <Notice text={listing.error} /> : null}
        {listing.loading && !data ? (
          <Empty text={t("common.loading")} />
        ) : !data || data.items.length === 0 ? (
          <Empty text={t("requirements.empty")} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("requirements.col.id")}</th>
                  <th>{t("requirements.col.title")}</th>
                  <th>{t("requirements.col.status")}</th>
                  <th>{t("requirements.col.priority")}</th>
                  <th>{t("requirements.col.source")}</th>
                  <th>{t("requirements.col.node")}</th>
                  <th>{t("requirements.col.updated")}</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.req_id}>
                    <td className="mono muted">{item.req_id}</td>
                    <td>
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => update({ req: item.req_id })}
                      >
                        {item.title}
                      </button>
                    </td>
                    <td>
                      <StatusBadge status={item.status} prefix="status" />
                    </td>
                    <td>{t(`requirements.priority.${item.priority}`) === `requirements.priority.${item.priority}` ? item.priority : t(`requirements.priority.${item.priority}`)}</td>
                    <td className="mono small">{item.source}</td>
                    <td className="mono small">{item.node_id || "—"}</td>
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

      {reqId ? (
        <div className="modal-backdrop" role="presentation" onMouseDown={() => update({ req: null })}>
          <div
            className="modal-panel modal-wide"
            role="dialog"
            aria-modal="true"
            aria-labelledby="requirement-detail-title"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <div className="modal-head">
              <h2 className="modal-title" id="requirement-detail-title">
                {t("requirements.detail.title")} · {reqId}
              </h2>
              <button type="button" className="btn" onClick={() => update({ req: null })}>
                {t("common.close")}
              </button>
            </div>
          {detail.error ? <Notice text={detail.error} /> : null}
          {detail.loading && !detail.data ? <Empty text={t("common.loading")} /> : null}
          {detail.data ? (
            <div className="detail-grid">
              <dl className="kv">
                <div className="kv-row">
                  <dt>{t("requirements.col.status")}</dt>
                  <dd>
                    <StatusBadge status={detail.data.requirement.status} prefix="status" />
                  </dd>
                </div>
                <div className="kv-row">
                  <dt>{t("requirements.col.priority")}</dt>
                  <dd>{detail.data.requirement.priority}</dd>
                </div>
                <div className="kv-row">
                  <dt>{t("requirements.detail.source")}</dt>
                  <dd className="mono small">{detail.data.requirement.source || "—"}</dd>
                </div>
                <div className="kv-row">
                  <dt>{t("requirements.detail.created")}</dt>
                  <dd className="mono small">{formatDateTime(detail.data.requirement.created_at)}</dd>
                </div>
                <div className="kv-row">
                  <dt>{t("requirements.detail.updated")}</dt>
                  <dd className="mono small">{formatDateTime(detail.data.requirement.updated_at)}</dd>
                </div>
              </dl>
              <div>
                <h3 className="sub-title">{t("requirements.detail.motivation")}</h3>
                <p className="prewrap">{detail.data.requirement.motivation || "—"}</p>
                <h3 className="sub-title">{t("requirements.detail.acceptance")}</h3>
                {detail.data.requirement.acceptance.length ? (
                  <ul className="plain-list">
                    {detail.data.requirement.acceptance.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                ) : (
                  <Empty text="—" />
                )}
                <h3 className="sub-title">{t("requirements.detail.changePoints")}</h3>
                {detail.data.requirement.change_points.length ? (
                  <ul className="plain-list">
                    {detail.data.requirement.change_points.map((item, index) => (
                      <li key={index} className="mono small">
                        {item}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty text="—" />
                )}
              </div>
              <div>
                <h3 className="sub-title">{t("requirements.detail.markdown")}</h3>
                {detail.data.markdown ? (
                  <pre className="code">{detail.data.markdown}</pre>
                ) : (
                  <Empty text={t("requirements.detail.missingMarkdown")} />
                )}
                {detail.data.markdown_truncated ? <p className="muted small">{t("common.truncated")}</p> : null}
              </div>
              <div>
                <h3 className="sub-title">{t("requirements.detail.tasks")}</h3>
                {detail.data.tasks.length ? (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>{t("tasks.col.id")}</th>
                          <th>{t("tasks.col.title")}</th>
                          <th>{t("tasks.col.status")}</th>
                          <th>{t("tasks.col.attempts")}</th>
                          <th>{t("tasks.col.updated")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.data.tasks.map((task) => (
                          <tr key={task.id}>
                            <td className="mono">
                              <a href={`/tasks?task=${task.id}`}>{task.id}</a>
                            </td>
                            <td>{task.title}</td>
                            <td>
                              <StatusBadge status={task.status} prefix="status" />
                            </td>
                            <td>{task.attempts}</td>
                            <td className="mono small">{formatDateTime(task.updated_at)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <Empty text={t("requirements.detail.noTasks")} />
                )}
                <h3 className="sub-title">{t("requirements.detail.events")}</h3>
                {detail.data.events.length ? (
                  <ul className="plain-list">
                    {detail.data.events.slice(0, 10).map((event) => (
                      <li key={event.id} className="small">
                        <span className="mono muted">{formatDateTime(event.ts)}</span> · {event.actor} ·{" "}
                        <span className="mono">{event.action}</span> · <span className="mono muted">{event.entity}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty text={t("requirements.detail.noEvents")} />
                )}
              </div>
            </div>
          ) : null}
          </div>
        </div>
      ) : null}
    </>
  );
}
