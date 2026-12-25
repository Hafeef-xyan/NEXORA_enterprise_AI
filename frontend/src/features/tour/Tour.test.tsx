import { screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { ROLES, userWithRole, type Role } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

import { tourKey } from "./toured";

/** Someone who has never signed in on this browser. */
function newcomer(role: Role) {
  const person = userWithRole(role);
  fakeBackend({ signedInAs: person });
  localStorage.removeItem(tourKey(person.user_id));
  return person;
}

/** Every card's text, from the first to the last. */
async function read(user: ReturnType<typeof renderApp>["user"]) {
  const cards: string[] = [];
  const dialog = await screen.findByRole("dialog");
  for (;;) {
    cards.push(dialog.textContent);
    const next = within(dialog).queryByRole("button", { name: "Next" });
    if (!next) return cards;
    await user.click(next);
  }
}

describe("the welcome tour", () => {
  it("opens once, on the first visit", async () => {
    const person = newcomer("sales");
    const { user, router } = renderApp("/");
    const dialog = await screen.findByRole("dialog", { name: "Welcome to NEXORA" });
    expect(await axeViolations()).toEqual([]);

    await user.click(within(dialog).getByRole("button", { name: "Next" }));
    await screen.findByRole("dialog", { name: "What you can ask about" });
    await waitFor(() =>
      expect(screen.getByRole("group", { name: "What you can ask about" })).toHaveFocus(),
    );
    await user.click(screen.getByRole("button", { name: "Skip the tour" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(localStorage.getItem(tourKey(person.user_id))).toBe("done");

    await router.navigate({ to: "/account" });
    await screen.findByRole("button", { name: "Take the tour again" });
    await router.navigate({ to: "/" });
    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it.each(ROLES)("shows %s only what the role can use", async (role) => {
    const { permissions } = newcomer(role);
    const { user } = renderApp("/");
    const text = (await read(user)).join("\n");
    const covers = (permission: string) => permissions.includes(permission);

    expect(text.includes("Payroll") || text.includes("payroll")).toBe(covers("hr:read"));
    expect(text.includes("Finance:")).toBe(covers("finance:read"));
    expect(text.includes("Sales:")).toBe(covers("sales:read"));
    expect(text.includes("Audit log:")).toBe(covers("audit:read"));
    expect(text).toContain("Daily briefing:");
  });

  it("can be taken again from the Account page", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const { user } = renderApp("/account");
    await user.click(await screen.findByRole("button", { name: "Take the tour again" }));
    expect(await read(user)).toHaveLength(5);
    await user.click(screen.getByRole("button", { name: "Back" }));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("works without Dottie", async () => {
    localStorage.setItem("nexora.dottie", "off");
    newcomer("sales");
    renderApp("/");
    const dialog = await screen.findByRole("dialog", { name: "Welcome to NEXORA" });
    expect(dialog.querySelector("svg.dottie")).toBeNull();
  });
});
