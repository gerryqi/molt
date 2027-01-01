import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppShell } from "./AppShell";
import { Overview } from "./Overview";
import { renderApp } from "@/test/render";
import summary from "@/test/fixtures/summary.json";

describe("AppShell + Overview", () => {
  it("renders the summary in zh-CN by default", async () => {
    renderApp(
      <AppShell>
        <Overview />
      </AppShell>,
    );
    expect(await screen.findByText(summary.meta.active_version)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Molt" })).toBeInTheDocument();
    expect(screen.getByText("已连接")).toBeInTheDocument();
    expect(screen.getByText("审计链完整")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "版本" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "预算与失败归因" })).toBeInTheDocument();
    expect(screen.getByText("LLM 预算")).toBeInTheDocument();
    expect(screen.getByText("侦察 Scout")).toBeInTheDocument();
    expect(screen.getByText("门禁（7 天，拒绝/总计）")).toBeInTheDocument();
    expect(screen.getByText(/proof_gate 1\/2/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "需求" })).toHaveAttribute("href", "/requirements");
    expect(screen.getByRole("link", { name: "运行状态" })).toHaveAttribute("href", "/ops");
  });

  it("shows the account menu and can request stopping the loop", async () => {
    renderApp(
      <AppShell>
        <Overview />
      </AppShell>,
    );
    await screen.findByText(summary.meta.active_version);
    expect(screen.getByRole("button", { name: /Administrator/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Administrator/ }));
    expect(screen.getByRole("menuitem", { name: "更改密码" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "用户管理" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "菜单管理" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "停止自进化" }));
    await waitFor(() => expect(screen.getByText("已请求停止自进化")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "与管家对话" })).toBeInTheDocument();
  });

  it("switches language and theme across the shared shell", async () => {
    renderApp(
      <AppShell>
        <Overview />
      </AppShell>,
    );
    await screen.findByText(summary.meta.active_version);
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(await screen.findByRole("heading", { name: "Molt" })).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText("Audit chain intact")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Versions" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Requirements" })).toBeInTheDocument();
    expect(window.localStorage.getItem("molt-lang")).toBe("en");
    expect(document.documentElement.lang).toBe("en");

    fireEvent.click(screen.getByRole("button", { name: "Theme" }));
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(window.localStorage.getItem("molt-theme")).toBe("dark");
  });
});
