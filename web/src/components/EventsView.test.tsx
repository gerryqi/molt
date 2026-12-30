import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EventsView } from "./EventsView";
import { renderApp } from "@/test/render";
import events from "@/test/fixtures/events.json";

describe("EventsView", () => {
  it("renders the first page, loads older pages with the cursor and expands details", async () => {
    renderApp(<EventsView />);
    const first = events.items[0];
    expect(await screen.findByText(`最新事件 #${events.latest_id}`)).toBeInTheDocument();
    const initialRows = screen.getAllByRole("button", { name: "详情" });
    expect(initialRows.length).toBe(40);

    fireEvent.click(screen.getByRole("button", { name: "加载更早" }));
    await waitFor(() => expect(screen.getAllByRole("button", { name: "详情" }).length).toBe(80));

    fireEvent.click(screen.getAllByRole("button", { name: "详情" })[0]);
    expect(await screen.findByText(/"redacted": true/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "关闭" })).toBeInTheDocument();
    expect(screen.getAllByText(first.entity).length).toBeGreaterThan(0);
  });

  it("filters by actor through the URL", async () => {
    renderApp(<EventsView />);
    await screen.findByText(`最新事件 #${events.latest_id}`);
    fireEvent.change(screen.getByLabelText("角色"), { target: { value: "anchor" } });
    await waitFor(() => expect(window.location.search).toContain("actor=anchor"));
    await waitFor(() => {
      expect(screen.getAllByRole("button", { name: "详情" }).length).toBeLessThanOrEqual(40);
    });
    expect(screen.getByRole("option", { name: /anchor/ })).toBeInTheDocument();
  });
});
