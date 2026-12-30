"use client";

import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { useI18n } from "@/i18n";
import { useAuth } from "@/lib/AuthContext";
import { useSummaryContext } from "@/lib/SummaryContext";
import { formatClock } from "@/lib/format";
import type { MenuItem } from "@/lib/types";
import { LangToggle } from "./LangToggle";
import { ThemeToggle } from "./ThemeToggle";
import { LoginView } from "./LoginView";
import { StewardChat } from "./StewardChat";

const FALLBACK_NAV: MenuItem[] = [
  { id: 1, key: "workshop", route: "/workshop", label_zh: "工坊", label_en: "Workshop", sort_order: 1, enabled: true },
  { id: 2, key: "events", route: "/events", label_zh: "事件", label_en: "Events", sort_order: 2, enabled: true },
  { id: 3, key: "settings", route: "/settings", label_zh: "设置", label_en: "Settings", sort_order: 3, enabled: true },
  { id: 4, key: "ops", route: "/ops", label_zh: "运行状态", label_en: "Ops", sort_order: 4, enabled: true },
];

function useOutsideClose(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!open) return;
    const handler = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) onClose();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [open, onClose]);
  return ref;
}

function PasswordDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const { changePassword } = useAuth();
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  const submit = async () => {
    if (busy) return;
    setError("");
    if (newPassword.length < 6) {
      setError(t("user.password.tooShort"));
      return;
    }
    if (newPassword !== confirm) {
      setError(t("user.password.mismatch"));
      return;
    }
    setBusy(true);
    const result = await changePassword(oldPassword, newPassword);
    setBusy(false);
    if (result.ok) {
      setDone(true);
    } else {
      setError(result.error || t("user.password.failed"));
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={onClose}>
      <div
        className="modal-panel modal-narrow"
        role="dialog"
        aria-modal="true"
        aria-labelledby="password-dialog-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="modal-head">
          <h2 className="section-title" id="password-dialog-title">
            {t("user.password.title")}
          </h2>
          <button type="button" className="btn" onClick={onClose}>
            {t("common.close")}
          </button>
        </div>
        {done ? (
          <p className="notice notice-ok" role="status">
            {t("user.password.done")}
          </p>
        ) : (
          <div className="grid gap-3">
            {error ? (
              <p className="notice notice-bad" role="alert">
                {error}
              </p>
            ) : null}
            <label className="field">
              <span>{t("user.password.old")}</span>
              <input
                className="input"
                type="password"
                value={oldPassword}
                autoComplete="current-password"
                onChange={(event) => setOldPassword(event.target.value)}
              />
            </label>
            <label className="field">
              <span>{t("user.password.new")}</span>
              <input
                className="input"
                type="password"
                value={newPassword}
                autoComplete="new-password"
                onChange={(event) => setNewPassword(event.target.value)}
              />
            </label>
            <label className="field">
              <span>{t("user.password.confirm")}</span>
              <input
                className="input"
                type="password"
                value={confirm}
                autoComplete="new-password"
                onChange={(event) => setConfirm(event.target.value)}
              />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={onClose}>
                {t("common.cancel")}
              </button>
              <button type="button" className="btn btn-primary" onClick={submit} disabled={busy}>
                {busy ? t("user.password.saving") : t("user.password.save")}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "/";
  const { t, lang } = useI18n();
  const { user, menus, loading, logout } = useAuth();
  const { data, connection, error } = useSummaryContext();
  const [menuOpen, setMenuOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const menuRef = useOutsideClose(menuOpen, () => setMenuOpen(false));

  useEffect(() => {
    if (user && pathname === "/login") {
      window.location.replace("/");
    }
  }, [user, pathname]);

  const connectionLabel =
    connection === "live"
      ? t("connection.live")
      : connection === "connecting"
        ? t("connection.connecting")
        : connection === "retrying"
          ? t("connection.retrying")
          : t("connection.error");
  const isContractError = Boolean(error && (error.includes("schema_version") || error.includes("shape") || error.includes("empty response")));

  if (pathname === "/login" || (loading && !user)) {
    if (user) {
      return (
        <div className="login-shell">
          <p className="muted">{t("common.loading")}</p>
        </div>
      );
    }
    return (
      <div className="login-shell">
        <LoginView />
      </div>
    );
  }
  if (!user) {
    return <LoginView />;
  }

  const navItems = (menus.length ? menus : FALLBACK_NAV).filter((item) => item.enabled);
  const navLabel = (item: MenuItem) => {
    const key = `nav.${item.key}`;
    const translated = t(key);
    if (translated !== key) return translated;
    return lang === "en" ? item.label_en || item.label_zh || item.key : item.label_zh || item.label_en || item.key;
  };
  const displayName = user.display_name || user.username;

  return (
    <div className="console">
      <header className="topbar">
        <div className="flex items-center gap-3">
          <span className="brand-dot" aria-hidden="true" />
          <div>
            <h1 className="title">{t("app.title")}</h1>
            <p className="muted small">{t("app.tagline")}</p>
          </div>
        </div>
        <div className="topbar-actions flex items-center gap-2 flex-wrap">
          <span className={connection === "live" ? "badge badge-ok" : "badge badge-warn"}>{connectionLabel}</span>
          {data ? (
            <span className={data.audit_valid ? "badge badge-ok" : "badge badge-bad"}>
              {data.audit_valid ? t("audit.ok") : t("audit.broken")}
            </span>
          ) : null}
          <LangToggle />
          <ThemeToggle />
          <div className="user-menu" ref={menuRef}>
            <button
              type="button"
              className="pill-btn user-btn"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              <span className="user-dot" aria-hidden="true" />
              {displayName}
            </button>
            {menuOpen ? (
              <div className="user-dropdown" role="menu">
                <div className="user-dropdown-head">
                  <span className="strong">{displayName}</span>
                  <span className="muted small">
                    {user.username} · {user.role}
                  </span>
                </div>
                <button
                  type="button"
                  role="menuitem"
                  className="dropdown-item"
                  onClick={() => {
                    setMenuOpen(false);
                    setPasswordOpen(true);
                  }}
                >
                  {t("user.menu.password")}
                </button>
                {user.role === "admin" ? (
                  <>
                    <a role="menuitem" className="dropdown-item" href="/settings" onClick={() => setMenuOpen(false)}>
                      {t("user.menu.settings")}
                    </a>
                    <a role="menuitem" className="dropdown-item" href="/users" onClick={() => setMenuOpen(false)}>
                      {t("user.menu.users")}
                    </a>
                    <a role="menuitem" className="dropdown-item" href="/menus" onClick={() => setMenuOpen(false)}>
                      {t("user.menu.menus")}
                    </a>
                  </>
                ) : null}
                <button
                  type="button"
                  role="menuitem"
                  className="dropdown-item"
                  onClick={() => {
                    setMenuOpen(false);
                    void logout();
                  }}
                >
                  {t("user.menu.logout")}
                </button>
              </div>
            ) : null}
          </div>
        </div>
      </header>

      <nav className="nav" aria-label={t("app.title")}>
        {navItems.map((item) => (
          <a
            key={item.key}
            href={item.route}
            className={pathname === item.route ? "nav-link active" : "nav-link"}
            aria-current={pathname === item.route ? "page" : undefined}
          >
            {navLabel(item)}
          </a>
        ))}
      </nav>

      {data?.meta.halted ? (
        <div className="banner banner-warn" role="status" aria-live="polite">
          <strong>{t("banner.halted.title")}</strong>
          <p className="small">{data.meta.halt_since ? t("banner.halted.body", { since: data.meta.halt_since }) : ""}</p>
          <p className="small">
            {data.meta.halt_reason
              ? t("banner.halted.reason", { reason: data.meta.halt_reason })
              : t("banner.halted.noReason")}
          </p>
        </div>
      ) : null}

      {data?.meta.deploy_failed ? (
        <div className="banner banner-bad" role="alert">
          <strong>{t("banner.deployFailed.title")}</strong>
          <p className="small">{t("banner.deployFailed.body", { version: data.meta.deploy_failed })}</p>
        </div>
      ) : null}

      {error ? (
        <div className="banner banner-bad" role="alert">
          <strong>{isContractError ? t("error.contract") : t("connection.error")}</strong>
          <p className="small mono">{error}</p>
        </div>
      ) : null}

      <main className="grid gap-4">{children}</main>

      <footer className="footer">
        {data ? (
          <span>
            {t("app.title")}: {t("footer.version", {
              product: data.product_version,
              api: data.schema_version,
              ledger: data.ledger_schema_version,
            })}
            {" · "}
            {t("footer.serverTime", { time: formatClock(data.generated_at) })}
          </span>
        ) : null}
      </footer>

      <StewardChat />
      {passwordOpen ? <PasswordDialog onClose={() => setPasswordOpen(false)} /> : null}
    </div>
  );
}
