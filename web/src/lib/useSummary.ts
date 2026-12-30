"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchSummary } from "@/lib/api";
import type { Summary } from "@/lib/types";

const BASE_INTERVAL = 2000;
const MAX_BACKOFF = 30000;

export type ConnectionState = "connecting" | "live" | "retrying" | "error";

export interface SummaryState {
  data: Summary | null;
  connection: ConnectionState;
  error: string | null;
  lastUpdated: number | null;
  refresh: () => void;
}

export function useSummary(): SummaryState {
  const [data, setData] = useState<Summary | null>(null);
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<number | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let failures = 0;
    let first = true;
    const controller = new AbortController();

    const schedule = (delay: number) => {
      if (!cancelled) timer = window.setTimeout(run, delay);
    };

    const run = async () => {
      if (cancelled) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden" && !first) {
        schedule(BASE_INTERVAL);
        return;
      }
      first = false;
      try {
        const summary = await fetchSummary(controller.signal);
        if (cancelled) return;
        failures = 0;
        setData(summary);
        setConnection("live");
        setError(null);
        setLastUpdated(Date.now());
        schedule(BASE_INTERVAL);
      } catch (err) {
        if (cancelled) return;
        failures += 1;
        setError(err instanceof Error ? err.message : String(err));
        setConnection(failures <= 1 ? "retrying" : "error");
        schedule(Math.min(BASE_INTERVAL * 2 ** failures, MAX_BACKOFF));
      }
    };

    void run();
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        if (timer !== undefined) window.clearTimeout(timer);
        void run();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      controller.abort();
      document.removeEventListener("visibilitychange", onVisible);
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [nonce]);

  const refresh = useCallback(() => setNonce((value) => value + 1), []);
  return { data, connection, error, lastUpdated, refresh };
}
