import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { KnowledgeView } from "./KnowledgeView";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import knowledge from "@/test/fixtures/knowledge.json";

describe("KnowledgeView", () => {
  it("shows trust badges and source metadata from the API payload", async () => {
    renderApp(<KnowledgeView />);
    expect(await screen.findByRole("heading", { name: "知识库" })).toBeInTheDocument();
    await waitFor(() => {
      const badges = document.body.textContent ?? "";
      expect(badges).toContain("历史遗留");
    });
  });

  it("renders operator and expiring entries with their trust labels", async () => {
    const payload = {
      ...knowledge,
      items: [
        {
          id: 9101,
          kind: "lesson",
          content: "operator hint kept in prompt",
          refs: "REQ-K-1",
          trust: "operator",
          source: "operator",
          sha256: "abcdef1234567890",
          expires_at: "2099-01-01T08:00:00+00:00",
          prompt_safe: true,
          layer: "lesson",
          decay_state: "stale",
          evidence_count: 2,
          conflict_open: 1,
          created_at: "2026-12-24T07:00:00+00:00",
        },
        {
          id: 9102,
          kind: "deployment",
          content: "quarantined note",
          refs: "",
          trust: "quarantine",
          source: "scout",
          sha256: "1234567890abcdef",
          expires_at: "",
          prompt_safe: false,
          layer: "other",
          decay_state: "fresh",
          evidence_count: 0,
          conflict_open: 0,
          created_at: "2026-12-24T07:01:00+00:00",
        },
      ],
      total: 2,
      kinds: [
        { kind: "lesson", count: 1 },
        { kind: "deployment", count: 1 },
      ],
    };
    server.use(http.get("*/api/v1/knowledge", () => HttpResponse.json(payload)));
    renderApp(<KnowledgeView />);
    expect(await screen.findByText("operator hint kept in prompt")).toBeInTheDocument();
    expect(screen.getByText("授权")).toBeInTheDocument();
    expect(screen.getByText("隔离")).toBeInTheDocument();
    expect(screen.getByText("衰减")).toBeInTheDocument();
    expect(screen.getByText("冲突 1")).toBeInTheDocument();
    expect(screen.getByText(/过期时间/)).toBeInTheDocument();
    expect(screen.getByText(/sha256:abcdef123456/)).toBeInTheDocument();
  });
});
