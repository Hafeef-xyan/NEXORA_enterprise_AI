import { screen, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { accountFor, TEST_PASSWORD, userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

const buyer = userWithRole("buyer");

async function openAccount() {
  fakeBackend({ signedInAs: buyer, accounts: [accountFor(buyer)] });
  const view = renderApp("/account");
  await screen.findByRole("heading", { name: "Account", level: 1 });
  return view;
}

function passwordForm() {
  return within(screen.getByRole("region", { name: "Password" }));
}

describe("the account page", () => {
  it("shows the profile and what the role allows, in plain words", async () => {
    await openAccount();

    const profile = within(screen.getByRole("region", { name: "Profile" }));
    expect(profile.getByText(buyer.username)).toBeInTheDocument();
    expect(profile.getByText("Procurement")).toBeInTheDocument();

    const access = within(screen.getByRole("region", { name: "What your role allows" }));
    expect(access.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      expect.stringContaining("Ask about operations"),
      expect.stringContaining("Ask about inventory"),
      expect.stringContaining("Search company policies"),
      expect.stringContaining("See customer and vendor contact details"),
    ]);
  });

  it("shows the access level and the branches answers cover", async () => {
    await openAccount();

    const access = within(screen.getByRole("region", { name: "Branch access" }));
    expect(access.getByText("Employee")).toBeInTheDocument();
    expect(
      within(access.getByRole("list", { name: "Your branches" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Kochi Main Branch"]);
    const profile = within(screen.getByRole("region", { name: "Profile" }));
    expect(profile.getByText("Kochi Main Branch")).toBeInTheDocument();
  });

  it("names the home branch outside the access, and marks what branch access holds back", async () => {
    const admin = userWithRole("admin");
    const limitedAdmin = {
      ...admin,
      branch_id: 3,
      branch: { id: 3, name: "Bengaluru Branch" },
      access: { ...admin.access, all_branches: false, branches: [admin.access.branches[0]!] },
    };
    fakeBackend({ signedInAs: limitedAdmin, accounts: [accountFor(limitedAdmin)] });
    renderApp("/account");
    await screen.findByRole("heading", { name: "Account", level: 1 });

    const profile = within(screen.getByRole("region", { name: "Profile" }));
    expect(profile.getByText("Bengaluru Branch")).toBeInTheDocument();
    const allowed = within(screen.getByRole("region", { name: "What your role allows" }));
    const heldBack = allowed
      .getAllByRole("listitem")
      .filter((item) => item.textContent?.includes("Needs access to every branch"))
      .map((item) => item.textContent?.match(/[a-z]+:[a-z]+/)?.[0]);
    expect(heldBack).toEqual(["data:read", "audit:read", "users:manage"]);
  });

  it("checks the new password is typed the same twice", async () => {
    const { user } = await openAccount();
    const form = passwordForm();

    await user.type(form.getByLabelText("Current password"), TEST_PASSWORD);
    await user.type(form.getByLabelText("New password"), "a-long-new-password");
    await user.type(form.getByLabelText("Confirm new password"), "a-long-new-passwort");
    await user.click(form.getByRole("button", { name: "Change password" }));

    expect(await form.findByText("The passwords don’t match.")).toBeInTheDocument();
  });

  it("shows the server's reason when it refuses the change", async () => {
    const { user } = await openAccount();
    const form = passwordForm();

    await user.type(form.getByLabelText("Current password"), "not-my-password");
    await user.type(form.getByLabelText("New password"), "a-long-new-password");
    await user.type(form.getByLabelText("Confirm new password"), "a-long-new-password");
    await user.click(form.getByRole("button", { name: "Change password" }));

    expect(await form.findByRole("alert")).toHaveTextContent("The current password is incorrect.");
  });

  it("signs out everywhere after a password change, and says why", async () => {
    const { user, router } = await openAccount();
    const form = passwordForm();

    await user.type(form.getByLabelText("Current password"), TEST_PASSWORD);
    await user.type(form.getByLabelText("New password"), "a-long-new-password");
    await user.type(form.getByLabelText("Confirm new password"), "a-long-new-password");
    await user.click(form.getByRole("button", { name: "Change password" }));

    expect(await screen.findByText("Password changed")).toBeInTheDocument();
    expect(screen.getByText("Sign in with your new password.")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/sign-in");
  });

  it("signs out every device after confirming", async () => {
    const { user } = await openAccount();

    await user.click(screen.getByRole("button", { name: "Sign out every device" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign out every device?" });
    await user.click(within(dialog).getByRole("button", { name: "Sign out every device" }));

    expect(await screen.findByText("You’re signed out on every device.")).toBeInTheDocument();
  });

  it("has no accessibility violations", async () => {
    await openAccount();

    expect(await axeViolations()).toEqual([]);
  });
});
