"use client";

import { useState } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { sendJson } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import { formatDateTime } from "@/lib/format";
import type { NovaActionResponse, NovaListResponse, NovaSeedResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

const SEED_PLACEHOLDER = `slug: my-tool
name: My Tool
pkg: my_tool

这里写项目目标与边界（至少 20 字）：它要解决什么问题、
成功长什么样。scout/steward/artisan 会围绕它自演进。`;

function StatusBadge({ status, t }: { status: string; t: (k: string) => string }) {
  const cls =
    status === "graduated"
      ? "badge badge-ok"
      : status === "archived"
        ? "badge badge-muted"
        : status === "paused"
          ? "badge badge-bad"
          : "badge badge-warn";
  return <span className={cls}>{t(`nova.status.${status}`) === `nova.status.${status}` ? status : t(`nova.status.${status}`)}</span>;
}

export function NovaView() {
  const { t } = useI18n();
  const { user } = useAuth();
  const { data, loading, error, reload } = useApi<NovaListResponse>("/api/v1/nova");
  const [seedText, setSeedText] = useState("");
  const [slug, setSlug] = useState("");
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState("");
  const [actionError, setActionError] = useState("");
  const [feedFor, setFeedFor] = useState("");
  const [feedText, setFeedText] = useState("");

  const isAdmin = user?.role === "admin";

  const seed = async () => {
    if (busy) return;
    setBusy("seed");
    setResult("");
    setActionError("");
    try {
      const res = await sendJson<NovaSeedResponse>("/api/v1/nova/seed", { seed_text: seedText, slug });
      setResult(t("nova.seedOk", { profile: res.profile_id, root: res.root }));
      setSeedText("");
      setSlug("");
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const graduate = async (pid: string) => {
    if (busy) return;
    if (!window.confirm(t("nova.graduateConfirm", { profile: pid }))) return;
    setBusy(pid);
    setResult("");
    setActionError("");
    try {
      const res = await sendJson<NovaActionResponse>(`/api/v1/nova/${encodeURIComponent(pid)}/graduate`, {});
      setResult(t("nova.graduatedOk", { tag: res.tag ?? "" }));
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const stop = async (pid: string) => {
    if (busy) return;
    if (!window.confirm(t("nova.stopConfirm", { profile: pid }))) return;
    setBusy(pid);
    setResult("");
    setActionError("");
    try {
      await sendJson<NovaActionResponse>(`/api/v1/nova/${encodeURIComponent(pid)}/stop`, {});
      setResult(t("nova.stoppedOk"));
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const resume = async (pid: string) => {
    if (busy) return;
    if (!window.confirm(t("nova.resumeConfirm", { profile: pid }))) return;
    setBusy(pid);
    setResult("");
    setActionError("");
    try {
      await sendJson<NovaActionResponse>(`/api/v1/nova/${encodeURIComponent(pid)}/resume`, {});
      setResult(t("nova.resumedOk"));
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const archive = async (pid: string) => {
    if (busy) return;
    if (!window.confirm(t("nova.archiveConfirm", { profile: pid }))) return;
    setBusy(pid);
    setResult("");
    setActionError("");
    try {
      await sendJson<NovaActionResponse>(`/api/v1/nova/${encodeURIComponent(pid)}/archive`, {});
      setResult(t("nova.archivedOk"));
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const feed = async (pid: string) => {
    if (busy) return;
    setBusy(pid);
    setResult("");
    setActionError("");
    try {
      await sendJson<{ ok: boolean }>("/api/v1/feed", { text: feedText, workspace: pid });
      setResult(t("nova.feedOk", { profile: pid }));
      setFeedText("");
      setFeedFor("");
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  return (
    <Card
      title={t("nova.title")}
      right={
        <button type="button" className="btn" onClick={reload}>
          {t("common.refresh")}
        </button>
      }
    >
      <p className="muted small">{t("nova.desc")}</p>
      {error ? <Notice text={error} /> : null}
      {result ? (
        <p className="notice notice-ok" role="status">
          {result}
        </p>
      ) : null}
      {actionError ? (
        <p className="notice notice-bad" role="alert">
          {actionError}
        </p>
      ) : null}
      {loading && !data ? <Empty text={t("common.loading")} /> : null}

      {data && !data.enabled ? <Notice text={t("nova.disabled")} /> : null}
      {data && data.enabled ? <span className="badge badge-ok">{t("nova.enabledBadge")}</span> : null}

      {data?.enabled ? (
        <div className="section">
          <h3 className="sub-title">{t("nova.seedTitle")}</h3>
          <p className="muted small">{t("nova.seedHint")}</p>
          <textarea
            className="input textarea"
            rows={6}
            value={seedText}
            placeholder={SEED_PLACEHOLDER}
            onChange={(event) => setSeedText(event.target.value)}
            aria-label={t("nova.seedText")}
          />
          <div className="chip-row" style={{ marginTop: 8, gap: 8 }}>
            <input
              className="input"
              style={{ width: 220 }}
              value={slug}
              placeholder={t("nova.slug")}
              onChange={(event) => setSlug(event.target.value)}
              aria-label={t("nova.slug")}
            />
            <button type="button" className="btn btn-primary" disabled={busy === "seed" || seedText.trim().length < 20} onClick={seed}>
              {busy === "seed" ? t("nova.seeding") : t("nova.seedSubmit")}
            </button>
          </div>
        </div>
      ) : null}

      {data ? (
        data.items.length === 0 ? (
          <Empty text={t("nova.empty")} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("nova.col.project")}</th>
                  <th>{t("nova.col.status")}</th>
                  <th>{t("nova.col.progress")}</th>
                  <th>{t("nova.col.tasksOpen")}</th>
                  <th>{t("nova.col.head")}</th>
                  <th>{t("nova.col.actions")}</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.profile_id}>
                    <td>
                      <div className="strong">{item.name}</div>
                      <div className="mono small muted">{item.profile_id}</div>
                      <div className="small muted">{item.goal}</div>
                      <div className="small muted">
                        {t("nova.createdBy")}: {item.created_by || "—"} · {formatDateTime(item.created_at)}
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={item.status} t={t} />
                      {item.status === "paused" && item.breaker ? (
                        <div className="small muted">{item.breaker}</div>
                      ) : null}
                      {typeof item.today_llm === "number" && typeof item.llm_quota === "number" && item.llm_quota > 0 ? (
                        <div className="mono small muted">{t("nova.llmUsage", { used: item.today_llm, quota: item.llm_quota })}</div>
                      ) : null}
                    </td>
                    <td className="mono small">
                      {Object.keys(item.requirements).length === 0
                        ? "—"
                        : Object.entries(item.requirements)
                            .map(([k, v]) => `${k}:${v}`)
                            .join("  ")}
                    </td>
                    <td className="mono">{item.open_tasks}</td>
                    <td className="mono small">{item.head || "—"}</td>
                    <td>
                      <div className="chip-row" style={{ gap: 6 }}>
                        {item.status === "paused" ? (
                          <button
                            type="button"
                            className="btn btn-primary"
                            disabled={Boolean(busy)}
                            onClick={() => resume(item.profile_id)}
                          >
                            {t("nova.resume")}
                          </button>
                        ) : null}
                        <button
                          type="button"
                          className="btn"
                          disabled={Boolean(busy) || item.status !== "incubating"}
                          onClick={() => {
                            setFeedFor(feedFor === item.profile_id ? "" : item.profile_id);
                            setFeedText("");
                          }}
                        >
                          {t("nova.feed")}
                        </button>
                        <button
                          type="button"
                          className="btn"
                          disabled={Boolean(busy) || item.status !== "incubating"}
                          onClick={() => stop(item.profile_id)}
                        >
                          {t("nova.stop")}
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger"
                          disabled={!isAdmin || Boolean(busy) || item.status !== "incubating"}
                          onClick={() => graduate(item.profile_id)}
                        >
                          {busy === item.profile_id ? t("nova.graduating") : t("nova.graduate")}
                        </button>
                        {item.status === "graduated" ? (
                          <button
                            type="button"
                            className="btn"
                            disabled={!isAdmin || Boolean(busy)}
                            onClick={() => archive(item.profile_id)}
                          >
                            {t("nova.archive")}
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : null}

      {feedFor ? (
        <div className="section" style={{ marginTop: 8 }}>
          <h3 className="sub-title">
            {t("nova.feed")} · {feedFor}
          </h3>
          <textarea
            className="input textarea"
            rows={4}
            value={feedText}
            placeholder={t("nova.feedText")}
            onChange={(event) => setFeedText(event.target.value)}
            aria-label={t("nova.feedText")}
          />
          <div className="chip-row" style={{ marginTop: 8, gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy === feedFor || feedText.trim().length < 20}
              onClick={() => feed(feedFor)}
            >
              {t("nova.feedSubmit")}
            </button>
            <button type="button" className="btn" onClick={() => setFeedFor("")}>
              {t("common.close")}
            </button>
          </div>
        </div>
      ) : null}
    </Card>
  );
}
