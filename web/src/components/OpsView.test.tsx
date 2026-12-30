import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { OpsView } from "./OpsView";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

function degradedOps() {
  return {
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
  };
}

describe("OpsView", () => {
  it("shows readiness, failed/warning banners and the full check table", async () => {
    server.use(http.get("*/api/v1/ops", () => HttpResponse.json(degradedOps())));
    renderApp(<OpsView />);
    expect(await screen.findByText("ledger_audit")).toBeInTheDocument();
    expect(screen.getByText("未就绪")).toBeInTheDocument();
    expect(screen.getByText("未通过检查")).toBeInTheDocument();
    expect(screen.getByText("警告项")).toBeInTheDocument();
    expect(screen.getAllByText(/heartbeat_scout/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("FAIL")).toHaveLength(1);
    expect(screen.getAllByText("OK")).toHaveLength(2);
  });

  it("renders the ready badge when every required check passes", async () => {
    const payload = degradedOps();
    payload.ready = true;
    payload.failed = [];
    payload.warnings = [];
    payload.checks = payload.checks.map((check) => ({ ...check, ok: true }));
    server.use(http.get("*/api/v1/ops", () => HttpResponse.json(payload)));
    renderApp(<OpsView />);
    expect(await screen.findByText("就绪")).toBeInTheDocument();
    expect(screen.queryByText("未通过检查")).not.toBeInTheDocument();
    expect(screen.queryByText("FAIL")).not.toBeInTheDocument();
  });
});
