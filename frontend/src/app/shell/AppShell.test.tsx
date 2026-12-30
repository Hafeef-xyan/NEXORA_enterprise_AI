import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { axeViolations } from "@/test/axe";
import { fakeAdmin } from "@/test/fake-admin";
import { fakeBackend } from "@/test/fake-backend";
import { KOCHI, ROLES, userWithRole, type Role } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

// "New conversation" (the assistant's home) sits above the main nav.
const ALL_USERS = ["Daily briefing", "Alerts", "Insights", "Document search"];
const ADMIN = [
  "Usage",
  "Users",
  "Documents",
  "Audit log",
  "Feedback",
  "System health",
  "Data browser",
];

// The done criterion for F1: each seed role sees exactly its own
// navigation, and the assistant offers exactly its own agents.
const EXPECTED: Record<Role, { nav: string[]; agents: string[] }> = {
  admin: {
    nav: [...ALL_USERS, ...ADMIN],
    agents: ["Sales", "Finance", "Operations", "Inventory", "HR", "Documents"],
  },
  sales: { nav: [...ALL_USERS, "Sales"], agents: ["Sales", "Inventory", "Documents"] },
  fin: { nav: [...ALL_USERS, "Sales"], agents: ["Sales", "Finance", "Documents"] },
  ops: { nav: ALL_USERS, agents: ["Operations", "Inventory", "Documents"] },
  buyer: { nav: ALL_USERS, agents: ["Operations", "Inventory", "Documents"] },
  cs: { nav: ALL_USERS, agents: ["Sales", "Documents"] },
  // People are never alerts.
  hr: {
    nav: ["Daily briefing", "Insights", "Document search", "Employees"],
    agents: ["HR", "Documents"],
  },
};

async function mainNavLinks() {
  // The wide-screen rail; the phone drawer renders the same list when open.
  const nav = await screen.findByRole("navigation", { name: "Main" });
  return within(nav)
    .getAllByRole("link")
    .map((link) => link.textContent);
}

describe.each(ROLES)("the %s role", (role) => {
  it("sees exactly its own screens and agents", async () => {
    fakeBackend({ signedInAs: userWithRole(role) });
    renderApp("/");

    expect(await mainNavLinks()).toEqual(EXPECTED[role].nav);

    const ask = await screen.findByRole("region", { name: "What you can ask" });
    const agents = within(ask)
      .getAllByRole("heading", { level: 3 })
      .map((heading) => heading.textContent);
    expect(agents).toEqual(EXPECTED[role].agents);
  });
});

describe("the shell", () => {
  it("marks the current screen", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin();
    renderApp("/admin/audit");

    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Audit log" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("link", { name: "Document search" })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("names the roles an agent list leaves out", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    renderApp("/");

    expect(
      await screen.findByText(
        /Not included in your role: Sales, Finance, Operations and Inventory/,
      ),
    ).toBeInTheDocument();
  });

  it("refuses an admin screen to another role, in plain words", async () => {
    fakeBackend({ signedInAs: userWithRole("fin") });
    renderApp("/admin/audit");

    expect(
      await screen.findByRole("heading", { name: "Audit log isn’t available for your role" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/The Finance role doesn’t include it/)).toBeInTheDocument();
  });

  it("hides screens that mix every branch from an admin limited to some", async () => {
    const limited = userWithRole("admin", {
      access: {
        level: "branch_manager",
        level_label: "Branch Manager",
        all_branches: false,
        branches: [KOCHI],
      },
    });
    fakeBackend({ signedInAs: limited });
    renderApp("/");

    expect(await mainNavLinks()).toEqual([...ALL_USERS, "Documents", "System health"]);
  });

  it("explains a blocked every-branch screen by branch, not by role", async () => {
    const limited = userWithRole("admin", {
      access: {
        level: "branch_manager",
        level_label: "Branch Manager",
        all_branches: false,
        branches: [KOCHI],
      },
    });
    fakeBackend({ signedInAs: limited });
    renderApp("/admin/audit");

    expect(
      await screen.findByRole("heading", { name: "Audit log needs access to every branch" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/your access covers Kochi Main Branch/)).toBeInTheDocument();
  });

  it("shows a not-found page inside the shell", async () => {
    fakeBackend({ signedInAs: userWithRole("fin") });
    renderApp("/no-such-page");

    expect(
      await screen.findByRole("heading", { name: "This page doesn’t exist" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });

  it("offers to try again when the API cannot be reached on load", async () => {
    server.use(http.post("*/api/v1/auth/refresh", () => HttpResponse.error()));
    const { user } = renderApp("/");

    expect(await screen.findByRole("heading", { name: "Can’t reach NEXORA" })).toBeInTheDocument();

    fakeBackend({ signedInAs: userWithRole("fin") });
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });

  it("has no accessibility violations", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    renderApp("/");
    await screen.findByRole("region", { name: "What you can ask" });

    expect(await axeViolations()).toEqual([]);
  });
});

describe("the command menu", () => {
  it("opens with Ctrl K and goes to a screen", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin();
    const { user, router } = renderApp("/");
    await screen.findByRole("navigation", { name: "Main" });

    await user.keyboard("{Control>}k{/Control}");
    const dialog = await screen.findByRole("dialog", { name: "Search NEXORA" });
    await user.type(within(dialog).getByRole("combobox"), "audit");
    await user.keyboard("{Enter}");

    expect(await screen.findByRole("heading", { name: "Audit log", level: 1 })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/admin/audit");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("offers only the screens the role may open", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const { user } = renderApp("/");
    await screen.findByRole("navigation", { name: "Main" });

    await user.click(screen.getAllByRole("button", { name: /Search/ })[0]!);
    const dialog = await screen.findByRole("dialog", { name: "Search NEXORA" });
    await user.type(within(dialog).getByRole("combobox"), "audit");

    expect(within(dialog).getByText(/Nothing matches/)).toBeInTheDocument();
  });
});
