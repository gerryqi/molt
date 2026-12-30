import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, afterEach } from "vitest";
import { RolesView } from "./RolesView";
import { TasksView } from "./TasksView";
import { renderApp } from "@/test/render";

function atSearch(search: string) {
  window.history.pushState({}, "", search ? `/roles?${search}` : "/");
}

describe("RolesView detail", () => {
  afterEach(() => atSearch(""));

  it("shows the three role cards in list mode", async () => {
    atSearch("");
    renderApp(<RolesView />);
    expect(await screen.findByText("侦察 Scout")).toBeInTheDocument();
    expect(screen.getAllByText("工匠 Artisan").length).toBeGreaterThan(0);
  });

  it("opens the detail page from the list and returns", async () => {
    atSearch("");
    renderApp(<RolesView />);
    fireEvent.click(await screen.findByRole("button", { name: "侦察 Scout" }));
    expect(await screen.findByRole("tab", { name: "轨迹" })).toBeInTheDocument();
    expect(window.location.search).toContain("role=scout");
    fireEvent.click(screen.getByRole("button", { name: /返回角色列表/ }));
    expect(await screen.findByRole("button", { name: "工匠 Artisan" })).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });

  it("opens the detail page with vitals and the trace tab", async () => {
    atSearch("role=scout");
    renderApp(<RolesView />);
    expect(await screen.findByText(/^◇ 任务 #78$/)).toBeInTheDocument();
    expect(screen.getByText("生成候选 diff")).toBeInTheDocument();
    expect(screen.getByText(/周期流水/)).toBeInTheDocument();
    expect(screen.getAllByText("失败").length).toBeGreaterThan(0);
    expect(screen.getAllByText("3").length).toBeGreaterThan(0);
  });

  it("filters the trace tab by task chips", async () => {
    atSearch("role=steward");
    renderApp(<RolesView />);
    const chip = await screen.findByRole("button", { name: /任务 #78 · 1/ });
    fireEvent.click(chip);
    expect(window.location.search).toContain("task=78");
    await waitFor(() => expect(screen.queryByText(/周期流水/)).not.toBeInTheDocument());
    expect(screen.getByText(/^◇ 任务 #78$/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "全部" }));
    expect(await screen.findByText(/周期流水/)).toBeInTheDocument();
  });

  it("switches to the log tab via URL-synced tabs", async () => {
    atSearch("role=steward");
    renderApp(<RolesView />);
    await screen.findByRole("tab", { name: "轨迹" });
    fireEvent.click(screen.getByRole("tab", { name: "日志" }));
    expect(await screen.findByText(/line one/)).toBeInTheDocument();
    expect(window.location.search).toContain("tab=log");
  });

  it("shows the task execution process in TasksView detail", async () => {
    window.history.pushState({}, "", "/tasks?task=78");
    renderApp(<TasksView />);
    expect(await screen.findByText("执行过程")).toBeInTheDocument();
    expect(await screen.findByText("生成候选 diff")).toBeInTheDocument();
    window.history.pushState({}, "", "/");
  });
});
