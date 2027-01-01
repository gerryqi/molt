import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TasksView } from "./TasksView";
import { renderApp } from "@/test/render";
import tasks from "@/test/fixtures/tasks.json";

describe("TasksView", () => {
  it("opens a task and shows its gate evidence", async () => {
    renderApp(<TasksView />);
    const first = tasks.items[0];
    expect((await screen.findAllByText(first.title)).length).toBeGreaterThan(0);

    fireEvent.click(screen.getAllByRole("button", { name: `${first.id}` })[0]);
    await waitFor(() => expect(window.location.search).toContain(`task=${first.id}`));

    expect(await screen.findByText("门禁证据")).toBeInTheDocument();
    expect(await screen.findByText("proof_gate")).toBeInTheDocument();
    expect(screen.getByText("拒绝")).toBeInTheDocument();
    expect(screen.getByText(/proof test already passes on base/)).toBeInTheDocument();
    expect(screen.getByText("跳过")).toBeInTheDocument();
  });
});
