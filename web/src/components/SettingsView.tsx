"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useI18n } from "@/i18n";
import { fetchApi, sendJson } from "@/lib/api";
import type { SettingsGroup, SettingsItem, SettingsResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

const INTERVAL_PRESETS_MIN = [15, 30, 60, 120, 360, 720, 1440];

type DraftValue = string | number | boolean;

function initialDrafts(data: SettingsResponse): Record<string, DraftValue> {
  const out: Record<string, DraftValue> = {};
  for (const group of data.groups) {
    for (const item of group.items) {
      out[item.key] = item.value as DraftValue;
    }
  }
  return out;
}

export function SettingsView() {
  const { t, lang } = useI18n();
  const [data, setData] = useState<SettingsResponse | null>(null);
  const [drafts, setDrafts] = useState<Record<string, DraftValue>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await fetchApi<SettingsResponse>("/api/v1/settings");
      setData(res);
      setDrafts(initialDrafts(res));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const canEdit = data?.role === "admin";
  const itemsByKey = useMemo(() => {
    const map: Record<string, SettingsItem> = {};
    for (const group of data?.groups ?? []) {
      for (const item of group.items) map[item.key] = item;
    }
    return map;
  }, [data]);

  const dirtyUpdates = useMemo(() => {
    const updates: Record<string, DraftValue> = {};
    for (const [key, draft] of Object.entries(drafts)) {
      const item = itemsByKey[key];
      if (!item) continue;
      if (draft !== item.value) updates[key] = draft;
    }
    return updates;
  }, [drafts, itemsByKey]);
  const dirtyCount = Object.keys(dirtyUpdates).length;

  const save = async () => {
    if (!canEdit || busy || dirtyCount === 0) return;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const res = await sendJson<SettingsResponse>("/api/v1/settings", { updates: dirtyUpdates }, "PUT");
      setData(res);
      setDrafts(initialDrafts(res));
      setNotice(t("settings.saved", { count: res.changed?.length ?? 0 }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const resetAll = async () => {
    if (!canEdit || busy) return;
    if (!window.confirm(t("settings.resetConfirm"))) return;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const res = await sendJson<SettingsResponse>("/api/v1/settings/reset", {}, "POST");
      setData(res);
      setDrafts(initialDrafts(res));
      setNotice(t("settings.resetDone", { count: res.changed?.length ?? 0 }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const label = (item: SettingsItem) => (lang === "en" ? item.label_en : item.label_zh);
  const desc = (item: SettingsItem) => (lang === "en" ? item.desc_en : item.desc_zh);
  const groupLabel = (group: SettingsGroup) => (lang === "en" ? group.label_en : group.label_zh);
  const setDraft = (key: string, value: DraftValue) => setDrafts((prev) => ({ ...prev, [key]: value }));

  const renderControl = (item: SettingsItem) => {
    const draft = drafts[item.key] ?? item.value;
    if (item.key === "scout.interval_seconds") {
      const seconds = Number(draft) || 0;
      const minutes = Math.round(seconds / 60);
      return (
        <div className="settings-interval">
          <div className="chip-row">
            {INTERVAL_PRESETS_MIN.map((preset) => (
              <button
                key={preset}
                type="button"
                className={seconds === preset * 60 ? "filter-chip active" : "filter-chip"}
                disabled={!canEdit || busy}
                onClick={() => setDraft(item.key, preset * 60)}
              >
                {t(`settings.preset.${preset}`)}
              </button>
            ))}
          </div>
          <div className="settings-inline">
            <input
              className="input input-narrow"
              type="number"
              min={1}
              max={1440}
              step={1}
              disabled={!canEdit || busy}
              value={minutes}
              aria-label={label(item)}
              onChange={(event) => setDraft(item.key, Math.max(1, Number(event.target.value) || 1) * 60)}
            />
            <span className="muted small">{t("settings.unit.minutes")}（{seconds}s）</span>
          </div>
        </div>
      );
    }
    if (item.key === "scout.idle_halt_seconds") {
      const seconds = Number(draft) || 0;
      const hours = Math.round((seconds / 3600) * 100) / 100;
      return (
        <div className="settings-inline">
          <input
            className="input input-narrow"
            type="number"
            min={1}
            max={168}
            step={1}
            disabled={!canEdit || busy}
            value={hours}
            aria-label={label(item)}
            onChange={(event) => setDraft(item.key, Math.max(1, Number(event.target.value) || 1) * 3600)}
          />
          <span className="muted small">{t("settings.unit.hours")}（{seconds}s）</span>
        </div>
      );
    }
    if (item.kind === "bool") {
      return (
        <label className="checkbox-row settings-toggle">
          <input
            type="checkbox"
            aria-label={label(item)}
            checked={Boolean(draft)}
            disabled={!canEdit || busy}
            onChange={(event) => setDraft(item.key, event.target.checked)}
          />
          <span>{Boolean(draft) ? t("settings.on") : t("settings.off")}</span>
        </label>
      );
    }
    return (
      <input
        className="input"
        disabled={!canEdit || busy}
        value={String(draft)}
        aria-label={label(item)}
        onChange={(event) => setDraft(item.key, event.target.value)}
      />
    );
  };

  return (
    <Card
      title={t("settings.title")}
      right={
        <div className="chip-row">
          {canEdit ? (
            <button type="button" className="btn" disabled={busy} onClick={resetAll}>
              {t("settings.reset")}
            </button>
          ) : null}
          <button type="button" className="btn" onClick={() => void load()}>
            {t("common.refresh")}
          </button>
          <button type="button" className="btn btn-primary" disabled={!canEdit || busy || dirtyCount === 0} onClick={save}>
            {busy ? t("settings.saving") : dirtyCount > 0 ? t("settings.saveDirty", { count: dirtyCount }) : t("settings.save")}
          </button>
        </div>
      }
    >
      {error ? <Notice text={error} /> : null}
      {notice ? (
        <p className="notice notice-ok" role="status">
          {notice}
        </p>
      ) : null}
      {data && !canEdit ? <p className="notice notice-warn">{t("settings.readonly")}</p> : null}
      {loading && !data ? <Empty text={t("common.loading")} /> : null}
      {data ? (
        <div className="grid gap-4">
          {data.groups.map((group) => (
            <section key={group.id} className="settings-group">
              <h3 className="sub-title">{groupLabel(group)}</h3>
              <div className="settings-list">
                {group.items.map((item) => (
                  <div key={item.key} className="settings-row">
                    <div className="settings-meta">
                      <div className="settings-label">
                        <span className="strong">{label(item)}</span>
                        <span className="badge badge-muted">{t(`settings.source.${item.source}`)}</span>
                        {item.module ? <span className="badge badge-muted">{item.module}</span> : null}
                        {item.updated_by ? (
                          <span className="muted small">
                            {t("settings.updatedBy", { user: item.updated_by, time: item.updated_at })}
                          </span>
                        ) : null}
                      </div>
                      <p className="muted small settings-desc">{desc(item)}</p>
                      <p className="muted small mono">key: {item.key}</p>
                    </div>
                    <div className="settings-control">{renderControl(item)}</div>
                  </div>
                ))}
              </div>
            </section>
          ))}
          <p className="muted small">{t("settings.footerNote")}</p>
        </div>
      ) : null}
    </Card>
  );
}
