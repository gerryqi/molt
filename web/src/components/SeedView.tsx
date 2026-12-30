"use client";

import { useState } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { sendJson } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { SeedResponse, SeedSaveResponse, FeedResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

function FeedCard({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<FeedResponse | null>(null);
  const [feedError, setFeedError] = useState("");

  const submit = async () => {
    if (busy) return;
    if (text.trim().length < 20) {
      setFeedError(t("feed.empty"));
      return;
    }
    setBusy(true);
    setFeedError("");
    try {
      const payload =
        workspace && workspace !== "self" ? { text, url, title, workspace } : { text, url, title };
      const res = await sendJson<FeedResponse>("/api/v1/feed", payload);
      setResult(res);
      setText("");
      setUrl("");
      setTitle("");
    } catch (err) {
      setFeedError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title={t("feed.title")}>
      <p className="muted small">{t("feed.desc")}</p>
      {workspace && workspace !== "self" ? (
        <p className="muted small mono">{t("feed.target", { workspace })}</p>
      ) : null}
      {result ? (
        <div className="notice notice-ok" role="status">
          <p>
            {t("feed.ok")} · {result.title}（{t("feed.queued")}: {result.queue_depth}）
          </p>
          {result.warning ? <p className="small">{result.warning}</p> : null}
        </div>
      ) : null}
      {feedError ? <Notice text={feedError} /> : null}
      <div className="grid gap-4">
        <label className="field">
          <span>{t("feed.text")} · {t("feed.textHint")}</span>
          <textarea className="input" rows={6} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("feed.url")}</span>
          <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" />
        </label>
        <label className="field">
          <span>{t("feed.titleField")}</span>
          <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-primary" onClick={submit} disabled={busy}>
            {busy ? t("feed.submitting") : t("feed.submit")}
          </button>
        </div>
      </div>
    </Card>
  );
}

export function SeedView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const spath = workspace ? `/api/v1/seed?workspace=${encodeURIComponent(workspace)}` : "/api/v1/seed";
  const { data, loading, error, reload } = useApi<SeedResponse>(spath);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SeedSaveResponse | null>(null);
  const [saveError, setSaveError] = useState("");

  const startEdit = () => {
    setDraft(data?.content ?? "");
    setSaveError("");
    setEditing(true);
  };

  const save = async () => {
    if (busy) return;
    setBusy(true);
    setSaveError("");
    try {
      const res = await sendJson<SeedSaveResponse>("/api/v1/seed", workspace ? { content: draft, workspace } : { content: draft });
      setResult(res);
      setEditing(false);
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
        title={t("seed.title")}
        right={
          <div className="chip-row">
            {data?.present ? (
              <button type="button" className="btn btn-primary" onClick={startEdit}>
                {t("seed.edit")}
              </button>
            ) : null}
            <button type="button" className="btn" onClick={reload}>
              {t("common.refresh")}
            </button>
          </div>
        }
      >
        {error ? <Notice text={error} /> : null}
        {result ? (
          <div className="notice notice-ok" role="status">
            <p>{result.message}</p>
            <p className="small">
              {t("seed.resultVersion", { version: result.seed_version })}
              {result.card ? ` · ${t("seed.resultCard", { action: result.card.action, req: result.card.req_id })}` : ""}
              {result.task ? ` · ${t("seed.resultTask", { id: result.task.id })}` : ""}
            </p>
          </div>
        ) : null}
        {loading && !data ? <Empty text={t("common.loading")} /> : null}
        {data && !data.present ? <Empty text={t("seed.empty")} /> : null}
        {data?.present ? (
          <div className="grid gap-4">
            <dl className="kv">
              <div className="kv-row">
                <dt>{t("seed.currentVersion")}</dt>
                <dd className="mono">v{data.version}</dd>
              </div>
              <div className="kv-row">
                <dt>{t("seed.mode")}</dt>
                <dd className="mono">{data.mode || "—"}</dd>
              </div>
              <div className="kv-row">
                <dt>{t("seed.workspace")}</dt>
                <dd className="mono">{data.workspace || "—"}</dd>
              </div>
              <div className="kv-row">
                <dt>{t("seed.updated")}</dt>
                <dd className="mono">{data.updated || "—"}</dd>
              </div>
              <div className="kv-row">
                <dt>{t("seed.sha")}</dt>
                <dd className="mono">{data.sha256}</dd>
              </div>
            </dl>
            <div>
              <h3 className="sub-title">{t("seed.goal")}</h3>
              <p className="prewrap">{data.goal || "—"}</p>
            </div>
            <div>
              <h3 className="sub-title">{t("seed.successCriteria")}</h3>
              {data.success_criteria.length ? (
                <ul className="plain-list">
                  {data.success_criteria.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              ) : (
                <Empty text="—" />
              )}
            </div>
            <div>
              <h3 className="sub-title">{t("seed.redLines")}</h3>
              {data.red_lines.length ? (
                <ul className="plain-list">
                  {data.red_lines.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              ) : (
                <Empty text="—" />
              )}
            </div>
            <div>
              <h3 className="sub-title">{t("seed.versions")}</h3>
              {data.versions.length ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>{t("seed.versions.col.version")}</th>
                        <th>{t("seed.versions.col.sha")}</th>
                        <th>{t("seed.versions.col.mode")}</th>
                        <th>{t("seed.versions.col.workspace")}</th>
                        <th>{t("seed.versions.col.created")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.versions.map((item) => (
                        <tr key={item.version}>
                          <td className="mono">v{item.version}</td>
                          <td className="mono small">{item.sha256.slice(0, 16)}</td>
                          <td className="mono small">{item.mode}</td>
                          <td className="mono small">{item.workspace || "—"}</td>
                          <td className="mono small">{formatDateTime(item.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <Empty text="—" />
              )}
            </div>
          </div>
        ) : null}
      </Card>

      <FeedCard workspace={workspace} />

      {editing ? (
        <div className="modal-backdrop" role="presentation" onMouseDown={() => !busy && setEditing(false)}>
          <div
            className="modal-panel modal-wide"
            role="dialog"
            aria-modal="true"
            aria-labelledby="seed-edit-title"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <div className="modal-head">
              <h2 className="modal-title" id="seed-edit-title">
                {t("seed.editTitle")}
              </h2>
              <button type="button" className="btn" onClick={() => setEditing(false)} disabled={busy}>
                {t("common.close")}
              </button>
            </div>
            <p className="muted small">{t("seed.editHint")}</p>
            {saveError ? (
              <p className="notice notice-bad" role="alert">
                {saveError}
              </p>
            ) : null}
            <label className="field">
              <span>{t("seed.contentLabel")}</span>
              <textarea
                className="input seed-editor"
                value={draft}
                rows={18}
                onChange={(event) => setDraft(event.target.value)}
              />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={() => setEditing(false)} disabled={busy}>
                {t("common.cancel")}
              </button>
              <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
                {busy ? t("seed.saving") : t("seed.save")}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
