"use client";

import { useState, type FormEvent } from "react";
import { useI18n } from "@/i18n";
import { useAuth } from "@/lib/AuthContext";

export function LoginView() {
  const { t } = useI18n();
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const result = await login(username.trim(), password);
    if (!result.ok) {
      setError(result.error || t("login.error"));
    }
    setBusy(false);
  };

  return (
    <div className="login-shell">
      <form className="login-card" onSubmit={onSubmit}>
        <div className="flex items-center gap-3">
          <span className="brand-dot" aria-hidden="true" />
          <h1 className="login-title">{t("app.title")}</h1>
        </div>
        <p className="muted small login-tagline">{t("app.tagline")}</p>
        {error ? (
          <p className="login-error" role="alert">
            {error}
          </p>
        ) : null}
        <label className="field">
          <span>{t("login.username")}</span>
          <input
            className="input"
            value={username}
            autoComplete="username"
            onChange={(event) => setUsername(event.target.value)}
            required
          />
        </label>
        <label className="field">
          <span>{t("login.password")}</span>
          <input
            className="input"
            type="password"
            value={password}
            autoComplete="current-password"
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        <button type="submit" className="btn btn-primary login-submit" disabled={busy}>
          {busy ? t("login.submitting") : t("login.submit")}
        </button>
        <p className="muted small">{t("login.hint")}</p>
      </form>
    </div>
  );
}
