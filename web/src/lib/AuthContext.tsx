"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { sendJson } from "./api";
import type { AuthMeResponse, MenuItem, User } from "./types";

export type AuthResult = { ok: boolean; error?: string };

export interface AuthValue {
  user: User | null;
  menus: MenuItem[];
  loading: boolean;
  login: (username: string, password: string) => Promise<AuthResult>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  changePassword: (oldPassword: string, newPassword: string) => Promise<AuthResult>;
}

const AuthContext = createContext<AuthValue | null>(null);

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { error?: { message?: string } };
    return body?.error?.message || `HTTP ${res.status}`;
  } catch {
    return `HTTP ${res.status}`;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [menus, setMenus] = useState<MenuItem[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const res = await fetch("/api/auth/me", { cache: "no-store", credentials: "same-origin" });
      if (!res.ok) {
        setUser(null);
        setMenus([]);
        return;
      }
      const data = (await res.json()) as AuthMeResponse;
      setUser(data.user);
      setMenus(data.menus ?? []);
    } catch {
      setUser(null);
      setMenus([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const onUnauthorized = () => {
      setUser(null);
    };
    window.addEventListener("molt-unauthorized", onUnauthorized);
    return () => window.removeEventListener("molt-unauthorized", onUnauthorized);
  }, [refresh]);

  const login = useCallback(async (username: string, password: string): Promise<AuthResult> => {
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        cache: "no-store",
        credentials: "same-origin",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (!res.ok) {
        return { ok: false, error: await errorMessage(res) };
      }
      const data = (await res.json()) as AuthMeResponse;
      setUser(data.user);
      setMenus(data.menus ?? []);
      return { ok: true };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await fetch("/api/auth/logout", { method: "POST", cache: "no-store", credentials: "same-origin" });
    } catch {
      /* ignore network errors on logout */
    }
    setUser(null);
    setMenus([]);
  }, []);

  const changePassword = useCallback(async (oldPassword: string, newPassword: string): Promise<AuthResult> => {
    try {
      await sendJson("/api/auth/password", { old_password: oldPassword, new_password: newPassword });
      return { ok: true };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  }, []);

  const value = useMemo<AuthValue>(
    () => ({ user, menus, loading, login, logout, refresh, changePassword }),
    [user, menus, loading, login, logout, refresh, changePassword],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
