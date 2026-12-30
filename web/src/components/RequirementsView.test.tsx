import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RequirementsView } from "./RequirementsView";
import { renderApp } from "@/test/render";
import requirements from "@/test/fixtures/requirements.json";
import requirementDetail from "@/test/fixtures/requirement_detail.json";

describe("RequirementsView", () => {
  it("renders fixtures and opens the detail panel from the URL state", async () => {
    renderApp(<RequirementsView />);
    const first = requirements.items[0];
    expect(await screen.findByText(first.req_id)).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector(".pager")?.textContent).toContain(`共 ${requirements.total} 条`));

    fireEvent.click(screen.getAllByRole("button", { name: "[redacted]" })[0]);
    await waitFor(() => expect(window.location.search).toContain(`req=${first.req_id}`));
    expect(await screen.findByText(`需求详情 · ${first.req_id}`)).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector("pre.code")?.textContent).toBe(requirementDetail.markdown));

    fireEvent.click(screen.getByRole("button", { name: "关闭" }));
    await waitFor(() => expect(window.location.search).toBe(""));
  });

  it("filters by status chip and keeps the filter in the URL", async () => {
    renderApp(<RequirementsView />);
    await screen.findByText(requirements.items[0].req_id);
    const deployed = requirements.statuses.find((item) => item.status === "deployed");
    expect(deployed).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: `已部署 ${deployed!.count}` }));
    await waitFor(() => expect(window.location.search).toContain("status=deployed"));
    await waitFor(() => {
      const table = document.querySelector("table") as HTMLElement;
      expect(within(table).getAllByText("已部署").length).toBeGreaterThan(0);
      expect(within(table).queryByText("阻塞")).not.toBeInTheDocument();
    });
  });
});
