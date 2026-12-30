"use client";

import { useState, type FormEvent } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { sendJson } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { UsersResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

export function UsersView() {
  const { t } = useI18n();
  const { data, loading, error, reload } = useApi<UsersResponse>("/api/v1/admin/users");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("operator");
  const [displayName, setDisplayName] = useState("");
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

  const createUser = async (event: FormEvent) => {
    event.preventDefault();
    await run(
      async () => {
        await sendJson("/api/v1/admin/users", {
          username: username.trim(),
          password,
          role,
          display_name: displayName.trim(),
        });
        setUsername("");
        setPassword("");
        setDisplayName("");
      },
      t("admin.users.created"),
    );
  };

  const changeRole = (id: number, nextRole: string) =>
    run(() => sendJson(`/api/v1/admin/users/${id}`, { role: nextRole }, "PUT"), t("admin.users.updated"));

  const resetPassword = (id: number) => {
    const next = window.prompt(t("admin.users.newPasswordPrompt"));
    if (!next) return;
    void run(() => sendJson(`/api/v1/admin/users/${id}`, { password: next }, "PUT"), t("admin.users.passwordReset"));
  };

  const removeUser = (id: number) => {
    if (!window.confirm(t("admin.users.deleteConfirm"))) return;
    void run(() => sendJson(`/api/v1/admin/users/${id}`, {}, "DELETE"), t("admin.users.deleted"));
  };

  return (
    <Card
      title={t("admin.users.title")}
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

      <form className="toolbar" onSubmit={createUser}>
        <input
          className="input"
          placeholder={t("admin.users.username")}
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          required
        />
        <input
          className="input"
          type="password"
          placeholder={t("admin.users.password")}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
        />
        <input
          className="input"
          placeholder={t("admin.users.displayName")}
          value={displayName}
          onChange={(event) => setDisplayName(event.target.value)}
        />
        <select className="select" value={role} onChange={(event) => setRole(event.target.value)} aria-label={t("admin.users.role")}>
          <option value="operator">{t("admin.role.operator")}</option>
          <option value="viewer">{t("admin.role.viewer")}</option>
          <option value="admin">{t("admin.role.admin")}</option>
        </select>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {t("admin.users.create")}
        </button>
      </form>

      {loading && !data ? <Empty text={t("common.loading")} /> : null}
      {data ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("admin.users.col.id")}</th>
                <th>{t("admin.users.col.username")}</th>
                <th>{t("admin.users.col.displayName")}</th>
                <th>{t("admin.users.col.role")}</th>
                <th>{t("admin.users.col.created")}</th>
                <th>{t("admin.users.col.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => (
                <tr key={item.id}>
                  <td className="mono muted">{item.id}</td>
                  <td className="mono">{item.username}</td>
                  <td>{item.display_name}</td>
                  <td>
                    <select
                      className="select"
                      value={item.role}
                      disabled={busy}
                      aria-label={t("admin.users.col.role")}
                      onChange={(event) => changeRole(item.id, event.target.value)}
                    >
                      <option value="admin">{t("admin.role.admin")}</option>
                      <option value="operator">{t("admin.role.operator")}</option>
                      <option value="viewer">{t("admin.role.viewer")}</option>
                    </select>
                  </td>
                  <td className="mono small">{formatDateTime(item.created_at)}</td>
                  <td>
                    <div className="chip-row">
                      <button type="button" className="btn" disabled={busy} onClick={() => resetPassword(item.id)}>
                        {t("admin.users.resetPassword")}
                      </button>
                      <button type="button" className="btn btn-danger" disabled={busy} onClick={() => removeUser(item.id)}>
                        {t("admin.users.delete")}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  );
}
