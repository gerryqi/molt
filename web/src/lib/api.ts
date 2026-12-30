import { API_SCHEMA_VERSION, type Summary } from "./types";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE ?? "").replace(/\/$/, "");

export class ContractError extends Error {}

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(message: string, status: number, code = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

function checkEnvelope(data: unknown): void {
  if (!data || typeof data !== "object") {
    throw new ContractError("empty response");
  }
  const version = (data as { schema_version?: unknown }).schema_version;
  if (typeof version === "number" && version !== API_SCHEMA_VERSION) {
    throw new ContractError(`schema_version ${version} != ${API_SCHEMA_VERSION}`);
  }
}

export async function fetchApi<T>(path: string, signal?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 8000);
  const onAbort = () => controller.abort();
  signal?.addEventListener("abort", onAbort);
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      cache: "no-store",
      signal: controller.signal,
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
    if (!res.ok) {
      let message = `HTTP ${res.status}`;
      let code = "";
      try {
        const body = (await res.json()) as { error?: { code?: string; message?: string } };
        if (body?.error?.message) message = `${message}: ${body.error.message}`;
        code = body?.error?.code ?? "";
      } catch {
        /* non-JSON error body */
      }
      if (res.status === 401 && !path.startsWith("/api/auth/")) {
        window.dispatchEvent(new Event("molt-unauthorized"));
      }
      throw new ApiError(message, res.status, code);
    }
    const data = (await res.json()) as T;
    checkEnvelope(data);
    return data;
  } finally {
    window.clearTimeout(timeout);
    signal?.removeEventListener("abort", onAbort);
  }
}

export async function sendJson<T>(path: string, body: unknown, method = "POST"): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    cache: "no-store",
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    let code = "";
    try {
      const data = (await res.json()) as { error?: { code?: string; message?: string } };
      if (data?.error?.message) message = data.error.message;
      code = data?.error?.code ?? "";
    } catch {
      /* non-JSON error body */
    }
    if (res.status === 401) window.dispatchEvent(new Event("molt-unauthorized"));
    throw new ApiError(message, res.status, code);
  }
  const data = (await res.json()) as T;
  checkEnvelope(data);
  return data;
}

export async function fetchSummary(signal?: AbortSignal): Promise<Summary> {
  const data = await fetchApi<Summary>("/api/v1/summary", signal);
  if (!data.meta || !data.roles || !data.counts) {
    throw new ContractError("unexpected summary shape");
  }
  return data;
}
