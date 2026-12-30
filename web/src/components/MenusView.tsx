"use client";

import { useState, type FormEvent } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { sendJson } from "@/lib/api";
import type { MenuItem, MenusResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

export function MenusView() {
  const { t } = useI18n();
  const { data, loading, error, reload } = useApi<MenusResponse>("/api/v1/admin/menus");
  const [drafts, setDrafts] = useState<Record<number, MenuItem>>({});
  const [key, setKey] = useState("");
  const [route, setRoute] = useState("");
  const [labelZh, setLabelZh] = useState("");
  const [labelEn, setLabelEn] = useState("");
  const [sortOrder, setSortOrder] = useState("99");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState("");

  const run = async (fn: () => Promise<unknown>, done: string) => {
    if (busy) return;
    setBusy(true);
    setNotice("");
    setActionError("");
    try {
      await fn();
      setNotice(done);
      reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const edit = (item: MenuItem, patch: Partial<MenuItem>) => {
    setDrafts((prev) => ({ ...prev, [item.id]: { ...(prev[item.id] ?? item), ...patch } }));
  };

  const saveMenu = (item: MenuItem) => {
    const draft = drafts[item.id] ?? item;
    void run(
      () =>
        sendJson(
          `/api/v1/admin/menus/${item.id}`,
          {
            route: draft.route,
            label_zh: draft.label_zh,
            label_en: draft.label_en,
            sort_order: draft.sort_order,
            enabled: draft.enabled,
          },
          "PUT",
        ),
      t("admin.menus.updated"),
    );
  };

  const addMenu = async (event: FormEvent) => {
    event.preventDefault();
    await run(async () => {
      await sendJson("/api/v1/admin/menus", {
        key: key.trim(),
        route: route.trim(),
        label_zh: labelZh.trim(),
        label_en: labelEn.trim(),
        sort_order: Number(sortOrder) || 0,
        enabled: true,
      });
      setKey("");
      setRoute("");
      setLabelZh("");
      setLabelEn("");
    }, t("admin.menus.created"));
  };

  const removeMenu = (item: MenuItem) => {
    if (!window.confirm(t("admin.menus.deleteConfirm", { key: item.key }))) return;
    void run(() => sendJson(`/api/v1/admin/menus/${item.id}`, {}, "DELETE"), t("admin.menus.deleted"));
  };

  return (
    <Card
      title={t("admin.menus.title")}
      right={
        <button type="button" className="btn" onClick={reload}>
          {t("common.refresh")}
        </button>
      }
    >
      {error ? <Notice text={error} /> : null}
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
      <form className="toolbar" onSubmit={addMenu}>
        <input className="input" placeholder={t("admin.menus.key")} value={key} onChange={(e) => setKey(e.target.value)} required />
        <input className="input" placeholder={t("admin.menus.route")} value={route} onChange={(e) => setRoute(e.target.value)} required />
        <input className="input" placeholder={t("admin.menus.labelZh")} value={labelZh} onChange={(e) => setLabelZh(e.target.value)} required />
        <input className="input" placeholder={t("admin.menus.labelEn")} value={labelEn} onChange={(e) => setLabelEn(e.target.value)} required />
        <input
          className="input input-narrow"
          type="number"
          value={sortOrder}
          aria-label={t("admin.menus.sort")}
          onChange={(e) => setSortOrder(e.target.value)}
        />
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {t("admin.menus.add")}
        </button>
      </form>
      {loading && !data ? <Empty text={t("common.loading")} /> : null}
      {data ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("admin.menus.col.key")}</th>
                <th>{t("admin.menus.col.route")}</th>
                <th>{t("admin.menus.col.labelZh")}</th>
                <th>{t("admin.menus.col.labelEn")}</th>
                <th>{t("admin.menus.col.sort")}</th>
                <th>{t("admin.menus.col.enabled")}</th>
                <th>{t("admin.menus.col.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => {
                const draft = drafts[item.id] ?? item;
                return (
                  <tr key={item.id}>
                    <td className="mono">{item.key}</td>
                    <td>
                      <input className="input input-sm" value={draft.route} onChange={(e) => edit(item, { route: e.target.value })} />
                    </td>
                    <td>
                      <input className="input input-sm" value={draft.label_zh} onChange={(e) => edit(item, { label_zh: e.target.value })} />
                    </td>
                    <td>
                      <input className="input input-sm" value={draft.label_en} onChange={(e) => edit(item, { label_en: e.target.value })} />
                    </td>
                    <td>
                      <input
                        className="input input-xs"
                        type="number"
                        value={draft.sort_order}
                        onChange={(e) => edit(item, { sort_order: Number(e.target.value) })}
                      />
                    </td>
                    <td>
                      <input
                        type="checkbox"
                        checked={draft.enabled}
                        aria-label={t("admin.menus.col.enabled")}
                        onChange={(e) => edit(item, { enabled: e.target.checked })}
                      />
                    </td>
                    <td>
                      <div className="chip-row">
                        <button type="button" className="btn" disabled={busy} onClick={() => saveMenu(item)}>
                          {t("admin.menus.save")}
                        </button>
                        <button type="button" className="btn btn-danger" disabled={busy} onClick={() => removeMenu(item)}>
                          {t("admin.menus.delete")}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  );
}
