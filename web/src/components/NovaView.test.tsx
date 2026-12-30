import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { NovaView } from "./NovaView";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

const novaList = {
  schema_version: 1,
  enabled: true,
  items: [
    {
      profile_id: "nova-demo-app",
      name: "Demo App",
      mode: "nova",
      status: "incubating",
      root: "D:/AI/nova/demo-app",
      pkg: "demo_app",
      goal: "命令行待办清单工具",
      created_at: "2026-12-29T08:00:00+00:00",
      created_by: "admin",
      requirements: { proposed: 2, deployed: 1 },
      open_tasks: 1,
      head: "ab12cd3",
      heartbeats: { scout: 120, steward: 300, artisan: null },
      last_event: "2026-12-29T08:20:00+00:00",
    },
  ],
};

describe("NovaView incubation console", () => {
  it("lists instances with stats and gates graduation for admins", async () => {
    server.use(http.get("*/api/v1/nova", () => HttpResponse.json(novaList)));
    renderApp(<NovaView />);
    expect(await screen.findByText("Demo App")).toBeTruthy();
    expect(screen.getByText("nova-demo-app")).toBeTruthy();
    expect(screen.getByText("孵化中")).toBeTruthy();
    expect(screen.getByText(/proposed:2/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "毕业验收" }).hasAttribute("disabled")).toBe(false);
  });

  it("seeds a project through the API and reports the new profile", async () => {
    const seen: Record<string, unknown>[] = [];
    server.use(
      http.get("*/api/v1/nova", () => HttpResponse.json(novaList)),
      http.post("*/api/v1/nova/seed", async ({ request }) => {
        seen.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({
          schema_version: 1,
          ok: true,
          profile_id: "nova-my-tool",
          root: "D:/AI/nova/my-tool",
          head: "fff000",
          files: ["README.md"],
        });
      }),
    );
    renderApp(<NovaView />);
    await screen.findByText("Demo App");
    fireEvent.change(screen.getByLabelText("种子内容"), {
      target: { value: "slug: my-tool\npkg: my_tool\n\n一个足够长的项目目标描述，用于孵化验证流程正确性。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "播种" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已孵化 nova-my-tool"));
    expect(seen[0]).toMatchObject({ slug: "" });
  });

  it("graduates an incubating instance after confirm", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const seen: string[] = [];
    server.use(
      http.get("*/api/v1/nova", () => HttpResponse.json(novaList)),
      http.post("*/api/v1/nova/nova-demo-app/graduate", () => {
        seen.push("graduate");
        return HttpResponse.json({
          schema_version: 1,
          ok: true,
          profile_id: "nova-demo-app",
          status: "graduated",
          tag: "graduated-20261229-0830",
        });
      }),
    );
    renderApp(<NovaView />);
    await screen.findByText("Demo App");
    fireEvent.click(screen.getByRole("button", { name: "毕业验收" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("graduated-20261229-0830"));
    expect(seen).toEqual(["graduate"]);
  });

  it("feeds a targeted item into the instance inbox", async () => {
    const seen: Record<string, unknown>[] = [];
    server.use(
      http.get("*/api/v1/nova", () => HttpResponse.json(novaList)),
      http.post("*/api/v1/feed", async ({ request }) => {
        seen.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({ ok: true, external_id: "operator:x", queue_depth: 1 });
      }),
    );
    renderApp(<NovaView />);
    await screen.findByText("Demo App");
    fireEvent.click(screen.getByRole("button", { name: "定向投料" }));
    fireEvent.change(screen.getByLabelText("投料正文（进入该实例的世界）"), {
      target: { value: "为孵化实例补充一条外部参考，正文至少要超过二十个字符的长度要求。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "投给该实例" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已投递到 nova-demo-app"));
    expect(seen[0]).toMatchObject({ workspace: "nova-demo-app" });
  });

  it("resumes a breaker-tripped instance", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const seen: string[] = [];
    server.use(
      http.get("*/api/v1/nova", () =>
        HttpResponse.json({
          schema_version: 1,
          enabled: true,
          items: [{ ...novaList.items[0], profile_id: "nova-indexer", status: "paused" }],
        }),
      ),
      http.post("*/api/v1/nova/nova-indexer/resume", () => {
        seen.push("resume");
        return HttpResponse.json({ schema_version: 1, ok: true, profile_id: "nova-indexer", status: "incubating" });
      }),
    );
    renderApp(<NovaView />);
    await screen.findByText("Demo App");
    expect(screen.getByText("已熔断")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "恢复孵化" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已恢复孵化"));
    expect(seen).toEqual(["resume"]);
  });

  it("archives a graduated instance", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    server.use(
      http.get("*/api/v1/nova", () =>
        HttpResponse.json({
          schema_version: 1,
          enabled: true,
          items: [{ ...novaList.items[0], profile_id: "nova-oldtool", status: "graduated" }],
        }),
      ),
      http.post("*/api/v1/nova/nova-oldtool/archive", () =>
        HttpResponse.json({ schema_version: 1, ok: true, profile_id: "nova-oldtool", status: "archived" }),
      ),
    );
    renderApp(<NovaView />);
    await screen.findByText("Demo App");
    fireEvent.click(screen.getByRole("button", { name: "归档" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已归档"));
  });

  it("shows the disabled notice when the feature flag is off", async () => {
    server.use(
      http.get("*/api/v1/nova", () => HttpResponse.json({ schema_version: 1, enabled: false, items: [] })),
    );
    renderApp(<NovaView />);
    expect(await screen.findByText(/nova.enabled/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "播种" })).toBeNull();
  });
});
