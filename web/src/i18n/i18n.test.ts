import { describe, expect, it } from "vitest";
import { translate } from "./index";

describe("translate", () => {
  it("defaults to zh-CN copy", () => {
    expect(translate("zh-CN", "app.title")).toBe("Molt");
    expect(translate("zh-CN", "nav.overview")).toBe("总览");
  });

  it("switches to English copy", () => {
    expect(translate("en", "app.title")).toBe("Molt");
    expect(translate("en", "overview.version.active")).toBe("Active");
  });

  it("interpolates parameters and keeps unknown placeholders", () => {
    expect(translate("zh-CN", "common.page", { from: 1, to: 15, total: 39 })).toBe("1–15 / 共 39 条");
    expect(translate("en", "role.heartbeat", { age: "5s" })).toBe("heartbeat 5s ago");
    expect(translate("en", "common.page", { from: 1 })).toBe("1–{to} of {total}");
  });

  it("falls back to the key when missing", () => {
    expect(translate("en", "does.not.exist")).toBe("does.not.exist");
    expect(translate("zh-CN", "does.not.exist")).toBe("does.not.exist");
  });
});
