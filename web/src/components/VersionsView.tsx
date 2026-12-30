"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { useUrlParams } from "@/lib/useUrlParams";
import { sendJson } from "@/lib/api";
import { formatBytes, formatDateTime } from "@/lib/format";
import type { RollbackResponse, VersionChangelogResponse, VersionsResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

function ChangelogBody({ markdown }: { markdown: string }) {
  const blocks: ReactNode[] = [];
  let paragraph: string[] = [];
  let list: string[] = [];

  const flushList = () => {
    if (!list.length) return;
    blocks.push(
      <ul key={`l${blocks.length}`} className="plain-list">
        {list.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    );
    list = [];
  };
  const flushParagraph = () => {
    if (!paragraph.length) return;
    blocks.push(
      <p key={`p${blocks.length}`} className="prewrap">
        {paragraph.join(" ")}
      </p>
    );
    paragraph = [];
  };

  for (const raw of markdown.split("\n")) {
    const line = raw.trimEnd();
    if (/^###\s+/.test(line)) {
      flushList();
      flushParagraph();
      blocks.push(
        <h3 key={`h${blocks.length}`} className="sub-title">
          {line.replace(/^###\s+/, "")}
        </h3>
      );
    } else if (line.trim().startsWith("- ")) {
      flushParagraph();
      list.push(line.trim().slice(2));
    } else if (/^\s+\S/.test(raw) && list.length) {
      list[list.length - 1] += " " + raw.trim();
    } else if (!line.trim()) {
      flushList();
      flushParagraph();
    } else {
      flushList();
      paragraph.push(line.trim());
    }
  }
  flushList();
  flushParagraph();
  return <div className="changelog-body">{blocks}</div>;
}

export function VersionsView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const vpath = workspace ? `/api/v1/versions?workspace=${encodeURIComponent(workspace)}` : "/api/v1/versions";
  const { data, loading, error, reload } = useApi<VersionsResponse>(vpath);
  const [params, update] = useUrlParams();
  const version = params.get("ver") ?? "";
  const changelog = useApi<VersionChangelogResponse>(
    version ? `/api/v1/versions/changelog?version=${encodeURIComponent(version)}` : null
  );
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState("");
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    if (!version) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") update({ ver: null });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [version, update]);

  const rollback = async (name: string) => {
    if (busy) return;
    if (!window.confirm(t("versions.rollbackConfirm", { version: name }))) return;
    setBusy(name);
    setResult("");
    setActionError("");
    try {
      const res = await sendJson<RollbackResponse>("/api/v1/versions/rollback", { version: name });
      setResult(t("versions.rollbackRequested", { version: res.pending_version }));
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  return (
    <Card
      title={t("versions.title")}
      right={
        <button type="button" className="btn" onClick={reload}>
          {t("common.refresh")}
        </button>
      }
    >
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
      {data && workspace && workspace !== "self" ? (
        <>
          <p className="muted small">{t("versions.instance.note")}</p>
          <h3 className="sub-title">{t("versions.instance.tags")}</h3>
          {(data.git_tags ?? []).length === 0 ? (
            <Empty text={t("versions.instance.tagsEmpty")} />
          ) : (
            <div className="chip-row" style={{ gap: 6, flexWrap: "wrap" }}>
              {(data.git_tags ?? []).map((tag) => (
                <span key={tag.name} className="badge badge-accent mono">
                  {tag.name}
                </span>
              ))}
            </div>
          )}
          <h3 className="sub-title">{t("versions.instance.commits")}</h3>
          {(data.git_commits ?? []).length === 0 ? (
            <Empty text={t("versions.instance.empty")} />
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>{t("versions.instance.col.hash")}</th>
                    <th>{t("versions.instance.col.time")}</th>
                    <th>{t("versions.instance.col.subject")}</th>
                  </tr>
                </thead>
                <tbody>
                  {(data.git_commits ?? []).map((commit) => (
                    <tr key={commit.hash}>
                      <td className="mono small">{commit.hash}</td>
                      <td className="mono small">{formatDateTime(commit.date)}</td>
                      <td>{commit.subject}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
      {data && (!workspace || workspace === "self") ? (
        <>
          <dl className="kv">
            <div className="kv-row">
              <dt>{t("overview.version.active")}</dt>
              <dd className="mono strong">{data.meta.active_version || "—"}</dd>
            </div>
            <div className="kv-row">
              <dt>{t("overview.version.previous")}</dt>
              <dd className="mono">{data.meta.previous_version || "—"}</dd>
            </div>
            <div className="kv-row">
              <dt>{t("overview.version.pending")}</dt>
              <dd className="mono">{data.meta.pending_version || "—"}</dd>
            </div>
            <div className="kv-row">
              <dt>{t("overview.version.deployFailed")}</dt>
              <dd className={data.meta.deploy_failed ? "mono bad" : "mono"}>{data.meta.deploy_failed || "—"}</dd>
            </div>
          </dl>
          {data.items.length === 0 ? (
            <Empty text={t("versions.empty")} />
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>{t("versions.col.name")}</th>
                    <th>{t("versions.col.created")}</th>
                    <th>{t("versions.col.releasedAt")}</th>
                    <th>{t("versions.col.size")}</th>
                    <th>{t("versions.col.flags")}</th>
                    <th>{t("versions.col.actions")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.name}>
                      <td className="mono">
                        <button type="button" className="link-btn" onClick={() => update({ ver: item.name })}>
                          {item.name}
                        </button>
                      </td>
                      <td className="mono small">{formatDateTime(item.created_at)}</td>
                      <td className="mono small">{item.released_at ? formatDateTime(item.released_at) : "—"}</td>
                      <td className="mono small">{formatBytes(item.bytes)}</td>
                      <td>
                        <div className="chip-row">
                          {item.active ? <span className="badge badge-ok">{t("overview.version.active")}</span> : null}
                          {item.previous ? (
                            <span className="badge badge-muted">{t("overview.version.previous")}</span>
                          ) : null}
                          {item.pending ? <span className="badge badge-warn">{t("overview.version.pending")}</span> : null}
                          {item.deploy_failed ? (
                            <span className="badge badge-bad">{t("overview.version.deployFailed")}</span>
                          ) : null}
                        </div>
                      </td>
                      <td>
                        {!item.active && item.has_src ? (
                          <button
                            type="button"
                            className="btn btn-danger"
                            disabled={Boolean(busy) || item.pending || Boolean(data.meta.pending_version)}
                            onClick={() => rollback(item.name)}
                          >
                            {busy === item.name ? t("versions.rollingBack") : t("versions.rollback")}
                          </button>
                        ) : (
                          <span className="muted small">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}

      {version ? (
        <div className="modal-backdrop" role="presentation" onMouseDown={() => update({ ver: null })}>
          <div
            className="modal-panel modal-wide"
            role="dialog"
            aria-modal="true"
            aria-labelledby="version-changelog-title"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <div className="modal-head">
              <h2 className="modal-title" id="version-changelog-title">
                {t("versions.changelog.title", { version })}
              </h2>
              <button type="button" className="btn" onClick={() => update({ ver: null })}>
                {t("common.close")}
              </button>
            </div>
            {changelog.error ? <Notice text={changelog.error} /> : null}
            {changelog.loading && !changelog.data ? <Empty text={t("common.loading")} /> : null}
            {changelog.data ? (
              changelog.data.found ? (
                <ChangelogBody markdown={changelog.data.markdown} />
              ) : (
                <Empty text={t("versions.changelog.empty")} />
              )
            ) : null}
          </div>
        </div>
      ) : null}
    </Card>
  );
}
