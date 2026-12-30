import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { SeedView } from "./SeedView";
import { VersionsView } from "./VersionsView";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import seedFixture from "@/test/fixtures/seed.json";
import versionsFixture from "@/test/fixtures/versions.json";

describe("SeedView online editing", () => {
  it("opens the editor, saves through the API and shows the Steward result", async () => {
    server.use(
      http.get("*/api/v1/seed", () =>
        HttpResponse.json({
          ...seedFixture,
          content: "# Molt 种子\nmode: self\n## 目标\n旧目标\n## 成功标准\n- 验收 A\n## 红线\n- 红线 A\n",
        }),
      ),
    );
    renderApp(<SeedView />);
    const editButton = await screen.findByRole("button", { name: "在线编辑" });
    fireEvent.click(editButton);
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("在线编辑种子");
    const editor = screen.getByLabelText("SEED.md 内容") as HTMLTextAreaElement;
    expect(editor.value).toContain("旧目标");
    fireEvent.change(editor, { target: { value: "# Molt 种子\nmode: self\n## 目标\n新目标\n" } });
    fireEvent.click(screen.getByRole("button", { name: "保存并通知管家" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("种子已更新"));
    expect(screen.getByRole("status").textContent).toContain("种子版本 v2");
    expect(screen.getByRole("status").textContent).toContain("需求卡 created");
  });
});

describe("SeedView operator feed (world-supply plan E)", () => {
  it("submits content through /api/v1/feed and shows the queued result", async () => {
    const seen: Record<string, unknown>[] = [];
    server.use(
      http.post("*/api/v1/feed", async ({ request }) => {
        seen.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({
          ok: true,
          external_id: "operator:deadbeef",
          queue_depth: 2,
          title: "三层证据链评估",
        });
      }),
    );
    renderApp(<SeedView />);
    const submitButton = await screen.findByRole("button", { name: "投递到世界" });
    fireEvent.click(submitButton);
    expect(await screen.findByText("请填写正文内容（至少 20 字）")).toBeTruthy();
    expect(seen.length).toBe(0);
    fireEvent.change(screen.getByLabelText(/正文内容/), {
      target: { value: "自进化系统的评估需要留出集与回归基线，本文给出三层证据链方法。" },
    });
    fireEvent.change(screen.getByLabelText(/来源链接/), { target: { value: "https://example.com/a" } });
    fireEvent.click(screen.getByRole("button", { name: "投递到世界" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已投递"));
    expect(seen[0]).toMatchObject({ url: "https://example.com/a" });
  });

  it("targets the workspace feed inbox when rendered inside a workspace", async () => {
    const seen: Record<string, unknown>[] = [];
    server.use(
      http.post("*/api/v1/feed", async ({ request }) => {
        seen.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({ ok: true, external_id: "operator:abc", queue_depth: 1, title: "t" });
      }),
    );
    renderApp(<SeedView workspace="nova-a" />);
    fireEvent.change(await screen.findByLabelText(/正文内容/), {
      target: { value: "为词频统计工具增加 --csv 导出选项的测试用例与验收标准，至少二十字。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "投递到世界" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已投递"));
    expect(seen[0]).toMatchObject({ workspace: "nova-a" });
  });
});

describe("VersionsView release time and rollback", () => {
  it("shows the release time column and requests a rollback for a non-active version", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderApp(<VersionsView />);
    expect((await screen.findAllByText(versionsFixture.meta.active_version)).length).toBeGreaterThan(0);
    expect(screen.getByRole("columnheader", { name: "发版时间" })).toBeInTheDocument();
    const target = versionsFixture.items.find((item) => !item.active && item.has_src);
    expect(target).toBeTruthy();
    const buttons = screen.getAllByRole("button", { name: "回滚到此版本" });
    expect(buttons.length).toBeGreaterThan(0);
    fireEvent.click(buttons[0]);
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已请求回滚到"));
  });
});
