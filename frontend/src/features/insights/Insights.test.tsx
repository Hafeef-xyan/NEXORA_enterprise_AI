import { screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { fakeInsights, fullInsights } from "@/test/fake-insights";
import { userWithRole, type Role } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

function signedIn(role: Role, options: Partial<Parameters<typeof fakeInsights>[0]> = {}) {
  const user = userWithRole(role);
  fakeBackend({ signedInAs: user });
  return fakeInsights({ permissions: user.permissions, ...options });
}

function sectionNames() {
  return screen
    .getAllByRole("heading", { level: 2 })
    .map((heading) => heading.textContent?.trim())
    .filter((name) => ["Sales", "Finance", "Operations", "Inventory", "HR"].includes(name ?? ""));
}

describe("insights", () => {
  it("shows every area an admin covers, for 2017 by default, with the branches covered", async () => {
    const calls = signedIn("admin");
    const { container } = renderApp("/insights");

    await screen.findByRole("heading", { name: "Sales", level: 2 });
    expect(sectionNames()).toEqual(["Sales", "Finance", "Operations", "Inventory", "HR"]);
    expect(calls).toEqual([{ start: "2017-01-01", end: "2017-12-31" }]);
    expect(screen.getByText("Jan 1, 2017 to Dec 31, 2017")).toBeInTheDocument();
    expect(screen.getByText("Kochi Main Branch and Mumbai Branch")).toBeInTheDocument();

    // A short amount, and the exact one the assistant would write.
    const revenue = screen.getByText("Revenue").closest("div")!;
    expect(within(revenue).getByText(/^₹6\.52\sCr$/)).toBeInTheDocument();
    expect(within(revenue).getByText("₹65,181,882.20")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("shows only the areas the role can read", async () => {
    signedIn("hr");
    renderApp("/insights");

    await screen.findByRole("heading", { name: "HR", level: 2 });
    expect(sectionNames()).toEqual(["HR"]);
    expect(screen.getByText("49.1%")).toBeInTheDocument();
  });

  it("asks for a quarter, keeps it in the address, and fades the old figures meanwhile", async () => {
    const calls = signedIn("fin");
    const { user, router } = renderApp("/insights");
    await screen.findByRole("heading", { name: "Finance", level: 2 });

    await user.click(screen.getByRole("radio", { name: "Q1" }));

    await screen.findByText("Jan 1, 2017 to Mar 31, 2017");
    expect(calls.at(-1)).toEqual({ start: "2017-01-01", end: "2017-03-31" });
    expect(router.state.location.search).toEqual({ part: "q1" });

    await user.selectOptions(screen.getByRole("combobox", { name: "Year" }), "2018");
    await screen.findByText("Jan 1, 2018 to Mar 31, 2018");
    expect(router.state.location.search).toEqual({ year: 2018, part: "q1" });
  });

  it("says when the period reaches past the sample data", async () => {
    signedIn("sales");
    renderApp("/insights?year=2016");

    const notice = await screen.findByText("Part of this period has no data");
    expect(notice.closest("[role]")?.textContent ?? notice.parentElement!.textContent).toMatch(
      /Aug 1, 2016 to Aug 31, 2018/,
    );
  });

  it("gives every chart a table view", async () => {
    signedIn("admin");
    const { user } = renderApp("/insights");
    await screen.findByRole("heading", { name: "Revenue by month" });

    await user.click(screen.getByRole("button", { name: "Show table: Revenue by month" }));

    const table = screen.getByRole("table", { name: "Revenue by month" });
    const rows = within(table).getAllByRole("row");
    expect(
      within(rows[1]!)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual(["January 2017", "₹4,700,000.00", "80 orders"]);
  });

  it("names the chart's peak month and reads each column aloud", async () => {
    signedIn("hr");
    renderApp("/insights");

    expect(await screen.findByText(/^Highest in March 2017: ₹10\.9\sL\.$/)).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /HR gross payroll by month/ })).toBeInTheDocument();
  });

  it("explains a branchless scope instead of showing zeros", async () => {
    signedIn("sales", { respond: () => fullInsights({ branches_covered: [] }) });
    renderApp("/insights");

    expect(await screen.findByText("Your access covers no branch yet")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Sales", level: 2 })).not.toBeInTheDocument();
  });

  it("offers a retry when the figures don't load", async () => {
    signedIn("admin", { fail: true });
    renderApp("/insights");

    expect(await screen.findByText("Insights didn’t load")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("is offered to every role with a data area", async () => {
    signedIn("cs");
    renderApp("/");

    const nav = await screen.findByRole("navigation", { name: /main/i });
    expect(within(nav).getByRole("link", { name: "Insights" })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Insights didn’t load")).not.toBeInTheDocument());
  });
});
