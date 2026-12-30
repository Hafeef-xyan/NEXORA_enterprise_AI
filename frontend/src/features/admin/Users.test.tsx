import { screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { fakeUsers, person } from "@/test/fake-users";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

const admin = userWithRole("admin");

const PEOPLE = [
  person(7, admin.username, { role: "admin" }),
  person(11, "asha.k.11"),
  person(12, "ravi.m.12", {
    status: "no_login",
    last_login_at: null,
    password_changed_at: null,
    active_sessions: 0,
  }),
  person(13, "meera.j.13", { status: "locked", locked_until: "2026-12-16T18:00:00Z" }),
];

function rows() {
  const table = screen.getByRole("table", { name: "People, by username" });
  return within(table).getAllByRole("row").slice(1);
}

async function openUsers(path = "/admin/users", options: Parameters<typeof fakeUsers>[0] = {}) {
  fakeBackend({ signedInAs: admin });
  const fake = fakeUsers({ people: PEOPLE, ...options });
  const view = renderApp(path);
  // An open side panel hides the page from screen readers, table too.
  await screen.findByRole("heading", { name: "Users", level: 1, hidden: true });
  return { ...view, fake };
}

describe("the Users screen", () => {
  it("lists everyone with their sign-in status and counts", async () => {
    const { container } = await openUsers();
    await screen.findByRole("table", { name: "People, by username" });

    expect(rows()).toHaveLength(4);
    expect(rows()[2]).toHaveTextContent("Ravi M");
    expect(rows()[2]).toHaveTextContent("No login");
    const tabs = screen.getByRole("group", { name: "Show people by sign-in status" });
    expect(within(tabs).getByRole("button", { name: /Active\s*2/ })).toBeInTheDocument();
    expect(within(tabs).getByRole("button", { name: /Locked\s*1/ })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("filters by status and search, and keeps them in the address", async () => {
    const { user, router } = await openUsers();
    await screen.findByRole("table", { name: "People, by username" });

    await user.click(screen.getByRole("button", { name: /No login/ }));
    expect(rows()).toHaveLength(1);
    expect(router.state.location.search).toMatchObject({ status: "no_login" });

    await user.click(screen.getByRole("button", { name: /Everyone/ }));
    await user.type(screen.getByRole("searchbox", { name: "Search" }), "meera");
    expect(rows()).toHaveLength(1);
    expect(rows()[0]).toHaveTextContent("Meera J");
  });

  it("searches for a first and last name", async () => {
    const { user } = await openUsers();
    await screen.findByRole("table", { name: "People, by username" });
    await user.type(screen.getByRole("searchbox", { name: "Search" }), "meera j");
    expect(screen.getByRole("searchbox", { name: "Search" })).toHaveValue("meera j");
    expect(rows()).toHaveLength(1);
  });

  it("says when nothing matches", async () => {
    await openUsers("/admin/users?q=nobody");
    expect(await screen.findByText("No one matches these filters")).toBeInTheDocument();
  });

  it("invites someone without a login", async () => {
    const { user, fake } = await openUsers("/admin/users?person=12");

    const panel = await screen.findByRole("dialog", { name: "Ravi M" });
    await user.click(within(panel).getByRole("button", { name: "Send invitation" }));

    expect(
      await screen.findByText("Invitation sent to ravi.m.12@nexora.test."),
    ).toBeInTheDocument();
    expect(fake.calls.actions).toEqual(["invite:12"]);
    await waitFor(() =>
      expect(within(panel).getByRole("button", { name: "Resend invitation" })).toBeInTheDocument(),
    );
  });

  it("says plainly when email isn't set up", async () => {
    const { user } = await openUsers("/admin/users?person=12", { emailConfigured: false });

    const panel = await screen.findByRole("dialog", { name: "Ravi M" });
    await user.click(within(panel).getByRole("button", { name: "Send invitation" }));

    expect(await screen.findByText("Email isn’t set up")).toBeInTheDocument();
  });

  it("asks before disabling sign-in", async () => {
    const { user, fake } = await openUsers("/admin/users?person=11");

    const panel = await screen.findByRole("dialog", { name: "Asha K" });
    await user.click(within(panel).getByRole("button", { name: "Disable sign-in" }));
    const confirm = await screen.findByRole("dialog", { name: "Disable sign-in for Asha K?" });
    expect(fake.calls.actions).toEqual([]);

    await user.click(within(confirm).getByRole("button", { name: "Disable sign-in" }));
    expect(await screen.findByText("Sign-in is off for Asha K.")).toBeInTheDocument();
    expect(fake.calls.actions).toEqual(["disable:11"]);
  });

  it("unlocks a locked account", async () => {
    const { user, fake } = await openUsers("/admin/users?person=13");

    const panel = await screen.findByRole("dialog", { name: "Meera J" });
    await user.click(within(panel).getByRole("button", { name: "Unlock" }));
    expect(await screen.findByText("Meera J can sign in again.")).toBeInTheDocument();
    expect(fake.calls.actions).toEqual(["unlock:13"]);
  });

  it("makes someone a Regional Manager of a region", async () => {
    const { user, fake } = await openUsers("/admin/users?person=11");

    const panel = await screen.findByRole("dialog", { name: "Asha K" });
    const access = within(within(panel).getByRole("region", { name: "Branch access" }));
    await user.selectOptions(access.getByLabelText("Level"), "regional_manager");
    expect(access.getByRole("button", { name: "Save access" })).toBeDisabled();

    await user.selectOptions(access.getByLabelText("Region"), "1");
    expect(access.getByText("Kochi Main Branch, Kozhikode Branch")).toBeInTheDocument();
    await user.click(access.getByRole("button", { name: "Save access" }));

    expect(await screen.findByText("Access saved for Asha K.")).toBeInTheDocument();
    expect(fake.calls.access).toEqual([
      { level: "regional_manager", region_id: 1, branch_ids: [] },
    ]);
    expect(await access.findByText(/Kerala · 2 branches/)).toBeInTheDocument();
  });

  it("assigns an employee several branches", async () => {
    const { user, fake } = await openUsers("/admin/users?person=11");

    const panel = await screen.findByRole("dialog", { name: "Asha K" });
    const access = within(within(panel).getByRole("region", { name: "Branch access" }));
    await user.click(access.getByRole("checkbox", { name: "Bengaluru Branch" }));
    await user.click(access.getByRole("checkbox", { name: "Hyderabad Branch" }));
    await user.click(access.getByRole("button", { name: "Save access" }));

    await screen.findByText("Access saved for Asha K.");
    expect(fake.calls.access).toEqual([{ level: "employee", region_id: null, branch_ids: [3, 5] }]);
  });

  it("doesn't let an admin disable or rescope their own account", async () => {
    await openUsers("/admin/users?person=7");

    const panel = await screen.findByRole("dialog", { name: "Test Admin" });
    expect(await within(panel).findByText(/You can’t change your own access/)).toBeInTheDocument();
    expect(
      within(panel).queryByRole("button", { name: "Disable sign-in" }),
    ).not.toBeInTheDocument();
    expect(within(panel).queryByLabelText("Level")).not.toBeInTheDocument();
  });

  it("gives a new hire a role before inviting them", async () => {
    const hire = person(20, "zoe.d.20", {
      role: "none",
      suggested_role: "sales",
      status: "no_login",
      active_sessions: 0,
    });
    const { user, fake } = await openUsers("/admin/users?person=20", { people: [hire] });

    const panel = await screen.findByRole("dialog", { name: "Zoe D" });
    expect(within(panel).getByRole("button", { name: "Send invitation" })).toBeDisabled();
    expect(await within(panel).findByLabelText("What they can do")).toHaveValue("sales");
    expect(await axeViolations(panel)).toEqual([]);
    await user.click(within(panel).getByRole("button", { name: "Save role" }));

    expect(await screen.findByText("Zoe D’s role is now Sales.")).toBeInTheDocument();
    expect(fake.calls.details).toEqual([{ role: "sales" }]);
    await user.click(within(panel).getByRole("button", { name: "Send invitation" }));
    expect(fake.calls.actions).toEqual(["invite:20"]);
  });

  it("never suggests making someone an administrator", async () => {
    const hire = person(20, "zoe.d.20", { role: "none", status: "no_login" });
    await openUsers("/admin/users?person=20", { people: [hire] });

    const panel = await screen.findByRole("dialog", { name: "Zoe D" });
    expect(await within(panel).findByLabelText("What they can do")).toHaveValue("");
    expect(within(panel).getByRole("button", { name: "Save role" })).toBeDisabled();
  });

  it("changes an email, and says when it's taken", async () => {
    const { user, fake } = await openUsers("/admin/users?person=11");

    const panel = await screen.findByRole("dialog", { name: "Asha K" });
    await user.click(within(panel).getByRole("button", { name: "Edit email" }));
    const field = within(panel).getByLabelText("Email address");
    await user.clear(field);
    await user.type(field, "ravi.m.12@nexora.test");
    await user.click(within(panel).getByRole("button", { name: "Save email" }));
    expect(
      await within(panel).findByText("Someone else already has this email."),
    ).toBeInTheDocument();

    await user.clear(field);
    await user.type(field, "asha@company.test");
    await user.click(within(panel).getByRole("button", { name: "Save email" }));
    expect(await screen.findByText("Email saved for Asha K.")).toBeInTheDocument();
    expect(fake.calls.details).toHaveLength(2);
    expect(within(panel).getByText("asha@company.test")).toBeInTheDocument();
  });

  it("leaves someone who left alone", async () => {
    await openUsers("/admin/users?person=21", {
      people: [person(21, "leo.p.21", { status: "left", active_sessions: 0 })],
    });

    const panel = await screen.findByRole("dialog", { name: "Leo P" });
    for (const name of ["Edit email", "Save role", "Enable sign-in", "Send invitation"]) {
      expect(within(panel).queryByRole("button", { name })).not.toBeInTheDocument();
    }
  });
});
