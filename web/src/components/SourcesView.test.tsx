import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { SourcesView } from "./SourcesView";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import sources from "@/test/fixtures/sources.json";

describe("SourcesView", () => {
  it("shows the enabled scan banner and an empty injection state by default", async () => {
    renderApp(<SourcesView />);
    expect(await screen.findByRole("heading", { name: "注入监测" })).toBeInTheDocument();
    expect(screen.getByText("注入扫描已启用；命中条目以 injection_suspicious 事件落账")).toBeInTheDocument();
    expect(screen.getByText("暂无注入事件")).toBeInTheDocument();
  });

  it("renders injection events with count, item source and matched patterns", async () => {
    server.use(
      http.get("*/api/v1/sources", () =>
        HttpResponse.json({
          ...sources,
          injection_scan_enabled: true,
          injection_events: [
            {
              id: 9001,
              ts: "2026-12-24T07:00:00+00:00",
              actor: "planner",
              entity: "planner:items",
              count: 1,
              items: [{ idx: 2, source: "github" }],
              patterns: ["en_ignore_previous"],
            },
          ],
        }),
      ),
    );
    renderApp(<SourcesView />);
    expect(await screen.findByText("planner:items")).toBeInTheDocument();
    await waitFor(() => {
      const table = document.querySelectorAll("table")[document.querySelectorAll("table").length - 1];
      expect(table.textContent).toContain("#2 github");
      expect(table.textContent).toContain("en_ignore_previous");
    });
    expect(screen.queryByText("暂无注入事件")).not.toBeInTheDocument();
  });

  it("shows effective world sources and edits them through a dialog", async () => {
    let received: Record<string, unknown> | null = null;
    server.use(
      http.patch("*/api/v1/sources", async ({ request }) => {
        received = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({
          ...sources,
          workspace: "self",
          github_watchlist: ["owner/new"],
          arxiv_queries: ["all:new"],
          ok: true,
        });
      }),
    );
    renderApp(<SourcesView />);
    expect(await screen.findByText("SWE-agent/SWE-agent")).toBeInTheDocument();
    expect(screen.getAllByText('all:"self-evolving"').length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "编辑世界源" }));
    const dialog = await screen.findByRole("dialog");
    const watch = screen.getByLabelText("GitHub 关注仓库") as HTMLTextAreaElement;
    const queries = screen.getByLabelText("arXiv 检索式") as HTMLTextAreaElement;
    expect(watch.value).toContain("SWE-agent/SWE-agent");
    expect(queries.value).toContain('all:"self-evolving"');

    fireEvent.change(watch, { target: { value: "owner/new\n\nowner/two" } });
    fireEvent.change(queries, { target: { value: "all:new" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(received).toEqual({
      workspace: "self",
      github_watchlist: ["owner/new", "owner/two"],
      arxiv_queries: ["all:new"],
    });
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已保存世界源配置"));
    expect(dialog).not.toBeInTheDocument();
  });
});
