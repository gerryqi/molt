import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WorkshopView } from "./WorkshopView";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import workshop from "@/test/fixtures/workshop.json";

function workspaceList(overrides: Record<string, unknown> = {}) {
  return { ...workshop, ...overrides };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("WorkshopView", () => {
  it("opens the seed form in a dialog and creates a new incubation", async () => {
    let received: Record<string, unknown> | null = null;
    server.use(
      http.get("*/api/v1/workspaces", () => HttpResponse.json(workspaceList())),
      http.post("*/api/v1/nova/seed", async ({ request }) => {
        received = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ schema_version: 1, profile_id: "nova-new", root: "D:/AI/nova/new", head: "abc" });
      }),
    );
    renderApp(<WorkshopView />);
    fireEvent.click(await screen.findByRole("button", { name: "＋ 新建孵化" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("新建孵化项目");

    fireEvent.change(screen.getByLabelText("种子内容"), {
      target: { value: "slug: new-tool\n\n这是一个足够长的项目目标描述，用于孵化新项目。" },
    });
    fireEvent.change(screen.getByLabelText("slug（可选，覆盖种子内 slug）"), { target: { value: "new-tool" } });
    fireEvent.click(screen.getByRole("button", { name: "创建" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(received).toEqual({
      seed_text: "slug: new-tool\n\n这是一个足够长的项目目标描述，用于孵化新项目。",
      slug: "new-tool",
      start_paused: true,
    });
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("nova-new"));
  });

  it("lists the host row even when there is no incubation yet", async () => {
    const host = (workshop.items as Array<Record<string, unknown>>).find((i) => i.mode === "self") ?? {};
    server.use(
      http.get("*/api/v1/workspaces", () =>
        HttpResponse.json(workspaceList({ items: [host], budget: undefined })),
      ),
    );
    renderApp(<WorkshopView />);
    expect(await screen.findByText("宿主 · 自进化")).toBeInTheDocument();
    expect(screen.getByText("Molt")).toBeInTheDocument();
    expect(screen.getByText("还没有孵化项目 → 从种子播种")).toBeInTheDocument();
  });

  it("edits a workspace in the same dialog", async () => {
    let patched: Record<string, unknown> | null = null;
    server.use(
      http.get("*/api/v1/workspaces", () => HttpResponse.json(workspaceList())),
      http.patch("*/api/v1/workspaces/nova-demo", async ({ request }) => {
        patched = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ schema_version: 1, ok: true, workspace: "nova-demo" });
      }),
    );
    renderApp(<WorkshopView />);
    fireEvent.click((await screen.findAllByRole("button", { name: "编辑" }))[0]);
    expect(await screen.findByRole("dialog")).toHaveTextContent("编辑项目");
    fireEvent.change(screen.getByLabelText("项目名称"), { target: { value: "Demo2" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(patched).toMatchObject({ project_name: "Demo2" });
  });

  it("deletes an incubating workspace instead of leaving a dead button", async () => {
    const incubating = workspaceList({
      items: (workshop.items as Record<string, unknown>[]).map((item) =>
        item.profile_id === "nova-demo" ? { ...item, status: "incubating", alive: false } : item,
      ),
    });
    let deleted = false;
    server.use(
      http.get("*/api/v1/workspaces", () => HttpResponse.json(incubating)),
      http.delete("*/api/v1/workspaces/nova-demo", () => {
        deleted = true;
        return HttpResponse.json({ schema_version: 1, ok: true, workspace: "nova-demo", status: "archived" });
      }),
    );
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderApp(<WorkshopView />);
    const deleteBtn = await screen.findByRole("button", { name: "删除" });
    expect(deleteBtn).not.toBeDisabled();
    fireEvent.click(deleteBtn);
    await waitFor(() => expect(deleted).toBe(true));
  });

  it("surfaces the Nova master switch state", async () => {
    server.use(http.get("*/api/v1/workspaces", () => HttpResponse.json(workspaceList({ nova_enabled: false }))));
    renderApp(<WorkshopView />);
    expect(await screen.findByText(/孵化模式（Nova）已在系统设置中关闭/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "＋ 新建孵化" })).toBeDisabled();
  });
});
