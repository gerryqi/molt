"use client";

import { useCallback, useEffect, useState } from "react";

export type UrlParamUpdates = Record<string, string | number | null>;

const SYNC_EVENT = "molt:url-params";

/**
 * Query-string state without Next router navigation: keeps pages static-export friendly.
 * Reads window.location.search on mount, updates via history.replaceState (shareable URLs).
 * All hook instances stay in sync: every update dispatches SYNC_EVENT so parent/child
 * components can each hold their own useUrlParams without going stale.
 */
export function useUrlParams(): [URLSearchParams, (updates: UrlParamUpdates) => void] {
  const [search, setSearch] = useState("");

  useEffect(() => {
    setSearch(window.location.search);
    const onSync = () => setSearch(window.location.search);
    window.addEventListener("popstate", onSync);
    window.addEventListener(SYNC_EVENT, onSync);
    return () => {
      window.removeEventListener("popstate", onSync);
      window.removeEventListener(SYNC_EVENT, onSync);
    };
  }, []);

  const update = useCallback((updates: UrlParamUpdates) => {
    const next = new URLSearchParams(window.location.search);
    for (const [key, value] of Object.entries(updates)) {
      if (value === null || value === "") next.delete(key);
      else next.set(key, String(value));
    }
    const qs = next.toString();
    window.history.replaceState(null, "", qs ? `?${qs}` : window.location.pathname);
    setSearch(qs ? `?${qs}` : "");
    window.dispatchEvent(new Event(SYNC_EVENT));
  }, []);

  return [new URLSearchParams(search), update];
}
