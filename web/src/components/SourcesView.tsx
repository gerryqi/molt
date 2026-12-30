"use client";

import { useState } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { sendJson } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import { formatDateTime, formatNumber } from "@/lib/format";
import type { SourcesResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

function linesOf(values: string[] | undefined): string {
  return (values ?? []).join("\n");
}

function parseLines(text: string): string[] {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

export function SourcesView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const { user } = useAuth();
  const wid = workspace || "self";
  const apiPath = workspace ? `/api/v1/sources?workspace=${encodeURIComponent(workspace)}` : "/api/v1/sources";
  const { data, loading, error, reload } = useApi<SourcesResponse>(apiPath);
  const [editing, setEditing] = useState(false);
  const [draftWatchlist, setDraftWatchlist] = useState("");
  const [draftQueries, setDraftQueries] = useState("");
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [notice, setNotice] = useState("");

  const canWrite = user?.role === "admin" || user?.role === "operator";
  const watchlist = data?.github_watchlist ?? [];
  const queries = data?.arxiv_queries ?? [];

  const openEditor = () => {
    setDraftWatchlist(linesOf(data?.github_watchlist));
    setDraftQueries(linesOf(data?.arxiv_queries));
    setSaveError("");
    setNotice("");
    setEditing(true);
  };

  const closeEditor = () => {
    if (busy) return;
    setEditing(false);
    setSaveError("");
  };

  const save = async () => {
    if (busy) return;
    setBusy(true);
    setSaveError("");
    setNotice("");
    try {
      const res = await sendJson<SourcesResponse>(
        "/api/v1/sources",
        {
          workspace: wid,
          github_watchlist: parseLines(draftWatchlist),
          arxiv_queries: parseLines(draftQueries),
        },
        "PATCH",
      );
      setEditing(false);
      setNotice(
        t("sources.saved", {
          watch: (res.github_watchlist ?? []).length,
          queries: (res.arxiv_queries ?? []).length,
        }),
      );
      reload();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Card
        title={t("sources.title")}
        right={
          <span className="chip-row" style={{ gap: 8 }}>
            {canWrite ? (
              <button type="button" className="btn btn-primary" onClick={openEditor}>
                {t("sources.edit")}
              </button>
            ) : null}
            <button type="button" className="btn" onClick={reload}>
              {t("common.refresh")}
            </button>
          </span>
        }
      >
        {error ? <Notice text={error} /> : null}
        {notice ? (
          <p className="notice notice-ok" role="status">
            {notice}
          </p>
        ) : null}
        {loading && !data ? <Empty text={t("common.loading")} /> : null}
        {data ? (
          <>
            <div className="chip-row">
              <span className="chip">
                <span className="chip-label">{t("sources.seen")}</span>
                <span className="chip-num">{formatNumber(data.seen_count)}</span>
              </span>
              {data.latest_cycle_ts ? (
                <span className="chip">
                  <span className="chip-label">{t("sources.lastCycle")}</span>
                  <span className="mono small">{formatDateTime(data.latest_cycle_ts)}</span>
                </span>
              ) : null}
              {data.cursors_updated_at ? (
                <span className="chip">
                  <span className="chip-label">{t("sources.cursorsUpdated")}</span>
                  <span className="mono small">{formatDateTime(data.cursors_updated_at)}</span>
                </span>
              ) : null}
            </div>
            <div className="grid gap-3" style={{ marginTop: 10 }}>
              <div>
                <h3 className="sub-title">{t("sources.watchlist")}</h3>
                {watchlist.length === 0 ? (
                  <Empty text={t("sources.watchlist.empty")} />
                ) : (
                  <div className="chip-row" style={{ gap: 6, flexWrap: "wrap" }}>
                    {watchlist.map((repo) => (
                      <span key={repo} className="badge badge-muted mono">
                        {repo}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <div>
                <h3 className="sub-title">{t("sources.queries")}</h3>
                {queries.length === 0 ? (
                  <Empty text={t("sources.queries.empty")} />
                ) : (
                  <ul className="plain-list">
                    {queries.map((query) => (
                      <li key={query} className="mono small">
                        {query}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>{t("sources.col.name")}</th>
                    <th>{t("sources.col.count")}</th>
                    <th>{t("sources.col.errors")}</th>
                    <th>{t("sources.col.status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.sources.map((source) => (
                    <tr key={source.name}>
                      <td className="mono">{source.name}</td>
                      <td>{source.count}</td>
                      <td>{source.errors}</td>
                      <td>
                        {source.errors > 0 ? (
                          <span className="badge badge-warn">{t("sources.status.errors")}</span>
                        ) : (
                          <span className="badge badge-ok">{t("sources.status.ok")}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </Card>

      {data ? (
        <>
          <Card title={t("sources.cycles.title")}>
            {data.cycles.length === 0 ? (
              <Empty text={t("sources.cycles.empty")} />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>{t("sources.cycles.col.time")}</th>
                      <th>{t("sources.cycles.col.action")}</th>
                      <th>{t("sources.cycles.col.fetched")}</th>
                      <th>{t("sources.cycles.col.fresh")}</th>
                      <th>{t("sources.cycles.col.written")}</th>
                      <th>{t("sources.cycles.col.llm")}</th>
                      <th>{t("sources.cycles.col.error")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.cycles.map((cycle) => (
                      <tr key={cycle.id}>
                        <td className="mono small">{formatDateTime(cycle.ts)}</td>
                        <td className="mono small">{cycle.action}</td>
                        <td>{cycle.fetched ?? "—"}</td>
                        <td>{cycle.fresh ?? "—"}</td>
                        <td>{cycle.written ?? "—"}</td>
                        <td>{cycle.llm_called === null ? "—" : cycle.llm_called ? t("common.yes") : t("common.no")}</td>
                        <td className="small bad">{cycle.error || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card title={t("sources.cursors.title")}>
            {Object.keys(data.cursors).length === 0 ? (
              <Empty text={t("sources.cursors.empty")} />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>{t("sources.cursors.col.key")}</th>
                      <th>{t("sources.cursors.col.value")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(data.cursors).map(([key, value]) => (
                      <tr key={key}>
                        <td className="mono small">{key}</td>
                        <td className="mono small">{value}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card title={t("sources.injection.title")}>
            <p className="muted small">
              {data.injection_scan_enabled ? t("sources.injection.enabled") : t("sources.injection.pending")}
            </p>
            {data.injection_events.length === 0 ? (
              <Empty text={t("sources.injection.empty")} />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>{t("sources.injection.col.time")}</th>
                      <th>{t("sources.injection.col.entity")}</th>
                      <th>{t("sources.injection.col.count")}</th>
                      <th>{t("sources.injection.col.items")}</th>
                      <th>{t("sources.injection.col.patterns")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.injection_events.map((event) => (
                      <tr key={event.id}>
                        <td className="mono small">{formatDateTime(event.ts)}</td>
                        <td className="mono small">{event.entity}</td>
                        <td>{event.count}</td>
                        <td className="mono small">
                          {event.items.length === 0
                            ? "—"
                            : event.items.map((item) => `#${item.idx ?? "?"} ${item.source}`.trim()).join(", ")}
                        </td>
                        <td className="mono small">
                          {event.patterns.length === 0 ? "—" : event.patterns.join(", ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      ) : null}

      {editing ? (
        <div className="modal-backdrop" role="presentation" onMouseDown={closeEditor}>
          <div
            className="modal-panel modal-wide"
            role="dialog"
            aria-modal="true"
            aria-labelledby="sources-edit-title"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <div className="modal-head">
              <h2 className="modal-title" id="sources-edit-title">
                {t("sources.editTitle")}
                {workspace ? ` · ${workspace}` : ""}
              </h2>
              <button type="button" className="btn" onClick={closeEditor} disabled={busy}>
                {t("common.close")}
              </button>
            </div>
            {saveError ? (
              <p className="notice notice-bad" role="alert">
                {saveError}
              </p>
            ) : null}
            <label className="field">
              <span>{t("sources.watchlist")}</span>
              <p className="muted small">{t("sources.watchlist.hint")}</p>
              <textarea
                className="input textarea"
                rows={6}
                value={draftWatchlist}
                placeholder={"SWE-agent/SWE-agent\nAider-AI/aider"}
                onChange={(event) => setDraftWatchlist(event.target.value)}
                aria-label={t("sources.watchlist")}
              />
            </label>
            <label className="field">
              <span>{t("sources.queries")}</span>
              <p className="muted small">{t("sources.queries.hint")}</p>
              <textarea
                className="input textarea"
                rows={6}
                value={draftQueries}
                placeholder={'all:"self-evolving"'}
                onChange={(event) => setDraftQueries(event.target.value)}
                aria-label={t("sources.queries")}
              />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={closeEditor} disabled={busy}>
                {t("common.cancel")}
              </button>
              <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
                {busy ? t("settings.saving") : t("workshop.save")}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
