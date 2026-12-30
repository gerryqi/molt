import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SettingsView } from "./SettingsView";
import { renderApp } from "@/test/render";

describe("SettingsView", () => {
  it("renders system settings and saves a Scout interval preset", async () => {
    renderApp(<SettingsView />);
    expect(await screen.findByRole("heading", { name: "系统设置" })).toBeInTheDocument();
    expect(await screen.findByText("Scout 轮询间隔（秒）")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "1 小时" }));
    const saveButton = screen.getByRole("button", { name: "保存设置（1 项修改）" });
    fireEvent.click(saveButton);
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已保存 1 项设置"));
  });

  it("toggles a feature switch and submits it", async () => {
    renderApp(<SettingsView />);
    await screen.findByText("世界巡查（Scout）");
    const toggle = screen.getByLabelText("世界巡查（Scout）");
    fireEvent.click(toggle);
    expect(screen.getByText("已关闭")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "保存设置（1 项修改）" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已保存 1 项设置"));
  });
});
