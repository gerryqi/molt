import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { artifact, events, requirementDetail, requirements, summary, taskDetail } from "./fixtures";

test("workshop home renders the summary and switches language/theme", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Molt" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "工坊" })).toBeVisible();
  await expect(page.getByText("已连接")).toBeVisible();
  await expect(page.getByText("审计链完整")).toBeVisible();
  await expect(page.locator("footer")).toContainText(`产品 v${summary.product_version}`);

  await page.getByRole("button", { name: "English" }).click();
  await expect(page.getByRole("heading", { name: "Workshop" })).toBeVisible();
  await expect(page.getByText("Audit chain intact")).toBeVisible();
  await expect(page.getByRole("link", { name: "Workshop" })).toHaveAttribute("href", "/workshop");

  await page.getByRole("button", { name: "Theme" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
});

test("requirements list filters in the URL and opens the detail panel", async ({ page }) => {
  await page.route("**/api/v1/requirements?*", (route) => {
    const url = new URL(route.request().url());
    const wanted = url.searchParams.get("status") ?? "";
    const blocked = { ...requirementDetail.requirement, status: "blocked" };
    const all = [blocked, ...requirements.items.slice(0, 3)];
    const items = wanted ? all.filter((item) => item.status === wanted) : all;
    return route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        ...requirements,
        total: items.length,
        statuses: [{ status: "blocked", count: 1 }],
        items,
      }),
    });
  });
  await page.goto("/requirements");
  await expect(page.getByRole("heading", { name: "需求队列" })).toBeVisible();
  const first = requirementDetail.requirement.req_id;
  await expect(page.getByText(first).first()).toBeVisible();

  await page.getByRole("button", { name: /阻塞/ }).click();
  await expect(page).toHaveURL(/status=blocked/);

  await page.goto("/requirements");
  await page.getByRole("button", { name: "[redacted]" }).first().click();
  await expect(page).toHaveURL(new RegExp(`req=${first}`));
  await expect(page.getByText(`需求详情 · ${first}`)).toBeVisible();
  await expect(page.locator("pre.code")).toContainText(requirementDetail.markdown);
  await page.getByRole("button", { name: "关闭" }).click();
  await expect(page).not.toHaveURL(/req=/);
});

test("tasks deep link opens the detail and loads an artifact", async ({ page }) => {
  const taskId = taskDetail.task.id;
  await page.goto(`/tasks?task=${taskId}`);
  await expect(page.getByText(`任务详情 · #${taskId}`)).toBeVisible();
  await expect(page.getByText(taskDetail.task.status === "merged" ? "已合入" : taskDetail.task.status).first()).toBeVisible();
  await page.getByRole("button", { name: new RegExp(artifact.name.replace(".", "\\.")) }).click();
  await expect(page.locator("pre.code").filter({ hasText: artifact.content }).first()).toBeVisible();
});

test("events stream loads older pages with the cursor and expands details", async ({ page }) => {
  await page.goto("/events");
  await expect(page.getByText(`最新事件 #${events.latest_id}`)).toBeVisible();
  await expect(page.getByRole("button", { name: "详情" })).toHaveCount(40);
  await page.getByRole("button", { name: "加载更早" }).click();
  await expect(page.getByRole("button", { name: "详情" })).toHaveCount(80);
  await page.getByRole("button", { name: "详情" }).first().click();
  await expect(page.locator("pre.code")).toContainText('"redacted": true');
});

test("ops page shows readiness and failed checks", async ({ page }) => {
  await page.route("**/api/v1/ops", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        schema_version: 1,
        ready: false,
        failed: ["heartbeat_scout"],
        warnings: ["disk_almost_full"],
        product_version: "0.1.0",
        checks: [
          { name: "ledger_audit", ok: true, required: true, detail: "hash chain verified" },
          { name: "disk_free", ok: true, required: true, detail: "512 MB free" },
          { name: "heartbeat_scout", ok: false, required: true, detail: "age=999s (max 420s)" },
        ],
      }),
    }),
  );
  await page.goto("/ops");
  await expect(page.getByRole("heading", { name: "运行状态" })).toBeVisible();
  await expect(page.getByText("未就绪", { exact: true })).toBeVisible();
  await expect(page.getByText("未通过检查", { exact: true })).toBeVisible();
  await expect(page.getByText("警告项", { exact: true })).toBeVisible();
  await expect(page.getByText("ledger_audit", { exact: true })).toBeVisible();
  await expect(page.getByText("FAIL", { exact: true })).toHaveCount(1);
  await expect(page.getByText("OK", { exact: true }).first()).toBeVisible();
});

test("navigation order and account menu follow the 1.6.0 console", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Molt" })).toBeVisible();
  await expect(page.locator(".nav a")).toHaveText(["工坊", "事件", "设置", "运行状态"]);
  await expect(page.locator("footer")).toContainText("Molt: 产品 v");
  await page.getByRole("button", { name: /Administrator/ }).click();
  await expect(page.getByRole("menuitem", { name: "更改密码" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "用户管理" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "菜单管理" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "注销" })).toBeVisible();
});

test("seed online editing reports the Steward result", async ({ page }) => {
  await page.goto("/seed");
  await page.getByRole("button", { name: "在线编辑" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("在线编辑种子")).toBeVisible();
  await dialog.getByLabel("SEED.md 内容").fill("# Molt 种子\nmode: self\n## 目标\n新目标\n");
  await dialog.getByRole("button", { name: "保存并通知管家" }).click();
  await expect(page.getByRole("status")).toContainText("种子已更新");
  await expect(page.getByRole("status")).toContainText("种子版本 v2");
});

test("versions page shows release time and rollback action", async ({ page }) => {
  page.on("dialog", (dialog) => dialog.accept());
  await page.goto("/versions");
  await expect(page.getByRole("columnheader", { name: "发版时间" })).toBeVisible();
  await expect(page.getByRole("button", { name: "回滚到此版本" }).first()).toBeVisible();
  await page.getByRole("button", { name: "回滚到此版本" }).first().click();
  await expect(page.getByRole("status")).toContainText("已请求回滚到");
});

test("system settings page saves a one-hour Scout interval", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "系统设置" })).toBeVisible();
  await expect(page.getByText("Scout 轮询间隔（秒）")).toBeVisible();
  await page.getByRole("button", { name: "1 小时" }).click();
  await page.getByRole("button", { name: /保存设置（1 项修改）/ }).click();
  await expect(page.getByRole("status")).toContainText("已保存 1 项设置");
});

test("overview passes an axe accessibility scan in light and dark themes", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("已连接")).toBeVisible();
  const scan = async () => {
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    return results.violations
      .filter((violation) => violation.impact === "serious" || violation.impact === "critical")
      .map((violation) => ({ id: violation.id, impact: violation.impact, nodes: violation.nodes.length }));
  };
  const light = await scan();
  await page.getByRole("button", { name: "主题" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  const dark = await scan();
  expect({ light, dark }, JSON.stringify({ light, dark })).toEqual({ light: [], dark: [] });
});

test("role detail opens from the list with vitals, trace rounds and the log tab", async ({ page }) => {
  await page.goto("/roles");
  await expect(page.getByRole("heading", { name: "角色详情" })).toBeVisible();
  await page.getByRole("button", { name: "侦察 Scout" }).click();
  await expect(page.getByRole("tab", { name: "轨迹" })).toBeVisible();
  await expect(page.getByText(/^◇ 任务 #78$/)).toBeVisible();
  await expect(page.getByText("生成候选 diff")).toBeVisible();
  await expect(page.getByText(/boom/)).toBeVisible();
  await page.getByRole("button", { name: "任务 #78 · 1" }).click();
  await expect(page).toHaveURL(/task=78/);
  await expect(page.getByText(/周期流水/)).toBeHidden();
  await page.getByRole("button", { name: "全部", exact: true }).click();
  await expect(page.getByText(/周期流水/)).toBeVisible();
  await page.getByRole("tab", { name: "日志" }).click();
  await expect(page.getByText("line one")).toBeVisible();
  await expect(page).toHaveURL(/rtab=log/);
  await page.getByRole("tab", { name: "工作项" }).click();
  await expect(page.getByText("该角色的任务")).toBeVisible();
  await page.getByRole("button", { name: "← 返回角色列表" }).click();
  await expect(page.getByRole("button", { name: "工匠 Artisan" })).toBeVisible();
});

test("task detail shows the execution process trace", async ({ page }) => {
  await page.goto(`/tasks?task=${taskDetail.task.id}`);
  await expect(page.getByText("执行过程")).toBeVisible();
  await expect(page.getByText("生成候选 diff")).toBeVisible();
  await expect(page.getByText("3214 tok")).toBeVisible();
});

test("workshop seeds an incubating project from a seed card", async ({ page }) => {
  await page.goto("/workshop");
  await expect(page.getByRole("heading", { name: "工坊" })).toBeVisible();
  await expect(page.getByText("Demo").first()).toBeVisible();
  await page.getByRole("button", { name: "＋ 新建孵化" }).click();
  await expect(page.getByText("新建孵化项目")).toBeVisible();
  await page.getByLabel("种子内容").fill("slug: my-tool\npkg: my_tool\n\n一个足够长的项目目标描述，用于孵化端到端验证流程。");
  await page.getByRole("button", { name: "创建" }).click();
  await expect(page.getByRole("status").first()).toContainText("已创建孵化项目 nova-my-tool");
});
