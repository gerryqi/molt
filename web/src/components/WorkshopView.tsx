"use client";

import { useState } from "react";
import Link from "next/link";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { sendJson } from "@/lib/api";
import { useAuth } from "@/lib/AuthContext";
import { formatDateTime } from "@/lib/format";
import type { WorkspaceActionResponse, WorkspaceItem, WorkspaceListResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

const SEED_PLACEHOLDER = `slug: my-tool
name: My Tool
pkg: my_tool

这里写项目目标与边界（至少 20 字）：它要解决什么问题、成功长什么样。`;

type DialogState = { mode: "seed" } | { mode: "edit"; item: WorkspaceItem } | null;

function beatClass(age: number | null | undefined): string {
  if (age === null || age === undefined) return "hb-off";
  if (age <= 30) return "hb-ok";
  if (age <= 120) return "hb-warn";
  return "hb-bad";
}

function statusTone(status: string, alive?: boolean): string {
  if (alive) return "badge badge-ok";
  if (status === "paused") return "badge badge-warn";
  if (status === "active" || status === "incubating") return "badge badge-warn";
  return "badge badge-muted";
}

export function WorkshopView() {
  const { t } = useI18n();
  const { user } = useAuth();
  const { data, loading, error, reload } = useApi<WorkspaceListResponse>("/api/v1/workspaces");
  const [busy, setBusy] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionOk, setActionOk] = useState("");
  const [dialog, setDialog] = useState<DialogState>(null);
  const [dialogError, setDialogError] = useState("");
  const [seedText, setSeedText] = useState("");
  const [slug, setSlug] = useState("");
  const [editName, setEditName] = useState("");
  const [editGoal, setEditGoal] = useState("");
  const [editQuota, setEditQuota] = useState("");

  const isAdmin = user?.role === "admin";
  const canWrite = isAdmin || user?.role === "operator";
  const mutex = data?.mutex;
  const novaDisabled = data?.nova_enabled === false;

  const act = async (path: string, body: unknown, method = "POST"): Promise<WorkspaceActionResponse | null> => {
    if (busy) return null;
    setBusy(path);
    setActionError("");
    setActionOk("");
    try {
      const res = await sendJson<WorkspaceActionResponse>(path, body, method);
      reload();
      return res;
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
      return null;
    } finally {
      setBusy("");
    }
  };

  const start = async (item: WorkspaceItem) => {
    if (item.mode === "self") {
      if (!window.confirm(t("workshop.startSelfConfirm", { n: mutex?.incubating_registered.length ?? 0 }))) return;
      const res = await act(`/api/v1/workspaces/self/start`, {});
      if (res) setActionOk(t("workshop.startedSelf", { paused: (res.paused ?? []).length }));
      return;
    }
    if (mutex?.self_running && !window.confirm(t("workshop.startNovaConfirm"))) return;
    const res = await act(`/api/v1/workspaces/${encodeURIComponent(item.profile_id)}/start`, {});
    if (res) setActionOk(t("workshop.startedNova", { profile: item.profile_id }));
  };

  const pause = async (item: WorkspaceItem) => {
    if (!window.confirm(t("workshop.pauseConfirm", { profile: item.name }))) return;
    const res = await act(`/api/v1/workspaces/${encodeURIComponent(item.profile_id)}/pause`, {});
    if (res) setActionOk(t("workshop.pausedOk", { profile: item.profile_id }));
  };

  const remove = async (item: WorkspaceItem) => {
    if (!window.confirm(t("workshop.deleteConfirm", { profile: item.name }))) return;
    const res = await act(`/api/v1/workspaces/${encodeURIComponent(item.profile_id)}`, {}, "DELETE");
    if (res) setActionOk(t("workshop.deletedOk", { profile: item.profile_id }));
  };

  const closeDialog = () => {
    if (busy) return;
    setDialog(null);
    setDialogError("");
  };

  const openSeedDialog = () => {
    setSeedText("");
    setSlug("");
    setDialogError("");
    setDialog({ mode: "seed" });
  };

  const openEditDialog = (item: WorkspaceItem) => {
    setEditName(item.name);
    setEditGoal(item.goal);
    setEditQuota(String(item.llm_quota ?? ""));
    setDialogError("");
    setDialog({ mode: "edit", item });
  };

  const submitDialog = async () => {
    if (!dialog || busy) return;
    setDialogError("");
    setActionError("");
    setActionOk("");
    if (dialog.mode === "seed") {
      setBusy("seed");
      try {
        const res = await sendJson<{ profile_id: string; root: string }>("/api/v1/nova/seed", {
          seed_text: seedText,
          slug,
          start_paused: true,
        });
        setActionOk(t("workshop.seededOk", { profile: res.profile_id }));
        setSeedText("");
        setSlug("");
        setDialog(null);
        reload();
      } catch (err) {
        setDialogError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusy("");
      }
      return;
    }
    setBusy("edit");
    try {
      await sendJson<WorkspaceActionResponse>(
        `/api/v1/workspaces/${encodeURIComponent(dialog.item.profile_id)}`,
        { project_name: editName, goal: editGoal, llm_quota: Number(editQuota || 0) },
        "PATCH",
      );
      setActionOk(t("workshop.updatedOk", { profile: dialog.item.profile_id }));
      setDialog(null);
      reload();
    } catch (err) {
      setDialogError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const items = data?.items ?? [];
  const selfRow = items.find((i) => i.mode === "self");
  const others = items.filter((i) => i.mode !== "self");
  const count = (s: string) => others.filter((i) => i.status === s).length;
  const llmTotal = items.reduce((acc, i) => acc + (i.today_llm ?? 0), 0);
  const seedInvalid = seedText.trim().length < 20;

  return (
    <Card
      title={t("workshop.title")}
      right={
        <span className="chip-row" style={{ gap: 8 }}>
          <button type="button" className="btn" onClick={reload}>
            {t("common.refresh")}
          </button>
          <button type="button" className="btn btn-primary" disabled={!canWrite || novaDisabled} onClick={openSeedDialog}>
            {t("workshop.newSeed")}
          </button>
        </span>
      }
    >
      <p className="muted small">{t("workshop.desc")}</p>
      {error ? <Notice text={error} /> : null}
      {novaDisabled ? (
        <p className="notice notice-warn" role="status">
          {t("workshop.novaDisabled")}{" "}
          <Link href="/settings">{t("workshop.openSettings")}</Link>
        </p>
      ) : null}
      {actionOk ? (
        <p className="notice notice-ok" role="status">
          {actionOk}
        </p>
      ) : null}
      {actionError ? (
        <p className="notice notice-bad" role="alert">
          {actionError}
        </p>
      ) : null}

      {data ? (
        <div className="chip-row" style={{ gap: 16, marginBottom: 10, flexWrap: "wrap" }}>
          <span className="small">
            <span className="muted">{t("workshop.host")}: </span>
            <span className={selfRow?.alive ? "badge badge-ok" : "badge badge-warn"}>
              {selfRow?.alive ? t("workshop.running") : t("workshop.stopped")}
            </span>
          </span>
          <span className="small">
            <span className="muted">{t("workshop.incubating")}: </span>
            <span className="badge badge-ok">
              {t("workshop.running")} {others.filter((i) => i.status === "incubating" && i.alive).length}
            </span>
            <span className="badge badge-warn">
              {t("workshop.paused")} {count("paused")}
            </span>
            <span className="badge badge-muted">
              {t("workshop.graduated")} {count("graduated")}
            </span>
          </span>
          <span className="small muted">
            {t("workshop.llmToday")}: {data.budget ? `${data.budget.used} / ${data.budget.global_max > 0 ? data.budget.global_max : "∞"}` : llmTotal}
            {data.budget && (data.budget.alive_incubating.length > 1
              ? ` · 均分 ${data.budget.per_instance_share}/实例`
              : "")}
          </span>
          <span className="small muted" style={{ marginLeft: "auto" }}>
            {t("workshop.mutexNote", { n: mutex?.max_incubating ?? 0 })}
          </span>
        </div>
      ) : null}

      {loading && !data ? <Empty text={t("common.loading")} /> : null}

      {data ? (
        [selfRow, ...others].filter(Boolean).length === 0 ? (
          <Empty text={t("workshop.empty")} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("workshop.col.project")}</th>
                  <th>{t("workshop.col.kind")}</th>
                  <th>{t("workshop.col.status")}</th>
                  <th>{t("workshop.col.beats")}</th>
                  <th>{t("workshop.col.llm")}</th>
                  <th>{t("workshop.col.lastEvent")}</th>
                  <th>{t("workshop.col.actions")}</th>
                </tr>
              </thead>
              <tbody>
                {[selfRow, ...others].filter(Boolean).map((item) => {
                  const it = item as WorkspaceItem;
                  const beats = Object.entries(it.heartbeats ?? {});
                  return (
                    <tr key={it.profile_id}>
                      <td>
                        <Link className="strong" href={`/w?id=${encodeURIComponent(it.profile_id)}`}>
                          {it.name}
                        </Link>
                        <div className="mono small muted">{it.root}</div>
                      </td>
                      <td>
                        {it.mode === "self" ? (
                          <span className="badge badge-accent">{t("workshop.kind.host")}</span>
                        ) : (
                          <span className="badge badge-muted">{t("workshop.kind.nova")}</span>
                        )}
                      </td>
                      <td>
                        <span className={statusTone(it.status, it.alive)}>
                          {it.alive
                            ? t("workshop.running")
                            : it.mode === "self"
                              ? it.status === "paused"
                                ? t("workshop.paused")
                                : t("workshop.stopped")
                              : it.status === "incubating"
                                ? t("workshop.stopped")
                                : it.status === "paused" && !it.breaker
                                  ? t("workshop.paused")
                                  : t(`nova.status.${it.status}`) === `nova.status.${it.status}`
                                    ? it.status
                                    : t(`nova.status.${it.status}`)}
                        </span>
                        {it.breaker ? <div className="small muted">{it.breaker}</div> : null}
                      </td>
                      <td className="mono small">
                        {beats.length === 0
                          ? "—"
                          : beats.map(([role, age]) => (
                              <span key={role} className="chip-row" style={{ gap: 4, marginRight: 8 }}>
                                <i className={beatClass(age)} />
                                {role}
                                {age === null || age === undefined ? " —" : ` ${age}s`}
                              </span>
                            ))}
                      </td>
                      <td className="mono small">
                        {it.today_llm ?? 0} /{" "}
                        {it.llm_quota && it.llm_quota > 0
                          ? it.llm_quota
                          : data?.budget?.global_max && data.budget.global_max > 0
                            ? data.budget.global_max
                            : "∞"}
                      </td>
                      <td className="small muted">
                        {it.last_event ? formatDateTime(it.last_event) : "—"}
                      </td>
                      <td>
                        <div className="chip-row" style={{ gap: 6 }}>
                          {(it.mode === "self" ? it.status === "active" || it.status === "incubating" : Boolean(it.alive)) ? (
                            <button
                              type="button"
                              className="btn"
                              disabled={Boolean(busy) || (it.mode === "self" && !isAdmin)}
                              onClick={() => pause(it)}
                            >
                              {t("workshop.pause")}
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-primary"
                              disabled={
                                Boolean(busy) ||
                                (it.mode === "self" && !isAdmin) ||
                                (it.mode !== "self" && novaDisabled) ||
                                it.status === "archived"
                              }
                              onClick={() => start(it)}
                            >
                              {it.status === "graduated" ? t("workshop.restart") : t("workshop.start")}
                            </button>
                          )}
                          {it.mode !== "self" ? (
                            <>
                              <button
                                type="button"
                                className="btn"
                                disabled={!canWrite || Boolean(busy)}
                                onClick={() => openEditDialog(it)}
                              >
                                {t("workshop.edit")}
                              </button>
                              <button
                                type="button"
                                className="btn btn-danger"
                                disabled={!isAdmin || Boolean(busy)}
                                onClick={() => remove(it)}
                              >
                                {t("workshop.delete")}
                              </button>
                            </>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )
      ) : null}

      {data && others.length === 0 ? (
        <p className="small muted" style={{ marginTop: 8 }}>
          {t("workshop.empty")}
        </p>
      ) : null}

      {dialog ? (
        <div className="modal-backdrop" role="presentation" onMouseDown={closeDialog}>
          <div
            className="modal-panel modal-wide"
            role="dialog"
            aria-modal="true"
            aria-labelledby="workshop-dialog-title"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <div className="modal-head">
              <h2 className="modal-title" id="workshop-dialog-title">
                {dialog.mode === "seed"
                  ? t("workshop.seedTitle")
                  : `${t("workshop.editTitle")} · ${dialog.item.profile_id}`}
              </h2>
              <button type="button" className="btn" onClick={closeDialog} disabled={Boolean(busy)}>
                {t("common.close")}
              </button>
            </div>
            {dialogError ? (
              <p className="notice notice-bad" role="alert">
                {dialogError}
              </p>
            ) : null}
            {dialog.mode === "seed" ? (
              <div className="grid gap-3">
                <p className="muted small">{t("workshop.seedHint")}</p>
                <label className="field">
                  <span>{t("workshop.seedText")}</span>
                  <textarea
                    className="input textarea"
                    rows={10}
                    value={seedText}
                    placeholder={SEED_PLACEHOLDER}
                    onChange={(event) => setSeedText(event.target.value)}
                    aria-label={t("workshop.seedText")}
                  />
                </label>
                <label className="field">
                  <span>{t("workshop.slug")}</span>
                  <input
                    className="input"
                    style={{ maxWidth: 320 }}
                    value={slug}
                    onChange={(event) => setSlug(event.target.value)}
                    aria-label={t("workshop.slug")}
                  />
                </label>
              </div>
            ) : (
              <div className="grid gap-3">
                <label className="field">
                  <span>{t("workshop.field.name")}</span>
                  <input
                    className="input"
                    value={editName}
                    onChange={(event) => setEditName(event.target.value)}
                    aria-label={t("workshop.field.name")}
                  />
                </label>
                <label className="field">
                  <span>{t("workshop.field.goal")}</span>
                  <textarea
                    className="input textarea"
                    rows={5}
                    value={editGoal}
                    onChange={(event) => setEditGoal(event.target.value)}
                    aria-label={t("workshop.field.goal")}
                  />
                </label>
                <label className="field">
                  <span>{t("workshop.field.quota")}</span>
                  <input
                    className="input input-narrow"
                    type="number"
                    min={0}
                    max={10000}
                    value={editQuota}
                    onChange={(event) => setEditQuota(event.target.value)}
                    aria-label={t("workshop.field.quota")}
                  />
                </label>
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={closeDialog} disabled={Boolean(busy)}>
                {t("common.cancel")}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={Boolean(busy) || (dialog.mode === "seed" && seedInvalid)}
                onClick={submitDialog}
              >
                {dialog.mode === "seed" ? t("workshop.seedSubmit") : t("workshop.save")}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </Card>
  );
}
