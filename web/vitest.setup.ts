import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, vi } from "vitest";
import { server } from "./src/test/server";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
}));

const originalFetch = globalThis.fetch.bind(globalThis);
globalThis.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
  let target: RequestInfo | URL = input;
  if (typeof target === "string" && target.startsWith("/")) {
    target = `${window.location.origin}${target}`;
  }
  return originalFetch(target, init);
}) as typeof fetch;

beforeAll(() => server.listen());
afterEach(() => {
  cleanup();
  server.resetHandlers();
  window.history.replaceState(null, "", "/");
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
  document.documentElement.lang = "zh-CN";
});
afterAll(() => server.close());
