import { expect, test } from "@playwright/test";
import { workshop } from "./fixtures";

test("workshop lists the host and incubating projects with actions", async ({ page }) => {
  await page.goto("/workshop");
  await expect(page.getByRole("heading", { name: "工坊" })).toBeVisible();
  const rows = page.locator("tbody tr");
  await expect(rows).toHaveCount(workshop.items.length);
  await expect(rows.nth(0)).toContainText("Molt");
  await expect(rows.nth(1)).toContainText("Demo");
  await expect(rows.nth(1)).toContainText("已暂停");
  await expect(page.getByRole("button", { name: "暂停" })).toBeVisible();
  await expect(page.getByRole("button", { name: "启动" })).toBeVisible();
});
