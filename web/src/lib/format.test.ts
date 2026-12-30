import { describe, expect, it } from "vitest";
import { formatAge, formatBytes, formatNumber, prettyDetails } from "./format";

describe("format helpers", () => {
  it("formats ages with s/m/h units", () => {
    expect(formatAge(null)).toBe("—");
    expect(formatAge(42)).toBe("42s");
    expect(formatAge(300)).toBe("5m");
    expect(formatAge(5400)).toBe("1.5h");
  });

  it("formats byte sizes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });

  it("formats numbers with Intl", () => {
    expect(formatNumber(1234567)).toBe(new Intl.NumberFormat().format(1234567));
  });

  it("pretty prints JSON details and passes raw text through", () => {
    expect(prettyDetails('{"b":1,"a":2}')).toBe('{\n  "b": 1,\n  "a": 2\n}');
    expect(prettyDetails("plain text")).toBe("plain text");
    expect(prettyDetails("")).toBe("");
  });
});
