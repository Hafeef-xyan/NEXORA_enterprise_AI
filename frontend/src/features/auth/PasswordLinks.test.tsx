import { screen, waitFor } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { fakeLinks } from "@/test/fake-users";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

import { linkToken } from "./link-token";

const NEW_PASSWORD = "a-long-new-password-1";

const RESET = {
  purpose: "password_reset",
  username: "asha.k.4",
  email: "asha.k.4@nexora.test",
  expires_at: "2026-12-16T18:30:00Z",
};

describe("forgot password", () => {
  it("is offered on the sign-in page", async () => {
    fakeBackend();
    fakeLinks();
    const { user, router } = renderApp("/sign-in");

    await user.click(await screen.findByRole("link", { name: "Forgot your password?" }));
    expect(await screen.findByRole("heading", { name: "Reset your password" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/forgot-password");
  });

  it("sends the request and says where to look, whatever the email", async () => {
    fakeBackend();
    const calls = fakeLinks();
    const { user } = renderApp("/forgot-password");

    await user.type(await screen.findByLabelText("Work email"), "asha.k.4@nexora.test");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));

    expect(await screen.findByRole("heading", { name: "Check your email" })).toBeInTheDocument();
    expect(screen.getByText(/If that email belongs to a NEXORA account/)).toBeInTheDocument();
    expect(calls.forgot).toEqual(["asha.k.4@nexora.test"]);
  });

  it("asks for a whole email before sending", async () => {
    fakeBackend();
    const calls = fakeLinks();
    const { user } = renderApp("/forgot-password");

    await user.type(await screen.findByLabelText("Work email"), "asha");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));

    expect(await screen.findByText("Enter a whole email address.")).toBeInTheDocument();
    expect(calls.forgot).toEqual([]);
  });
});

describe("a reset link", () => {
  it("reads the token from the fragment only", () => {
    expect(linkToken("#token=abc123")).toBe("abc123");
    expect(linkToken("token=abc123")).toBe("abc123");
    expect(linkToken("")).toBeNull();
    expect(linkToken("#other=1")).toBeNull();
  });

  it("sets a new password, drops the token from the address, then asks to sign in", async () => {
    fakeBackend();
    const calls = fakeLinks({ links: { tok1: RESET } });
    const { user, router } = renderApp("/reset-password#token=tok1");

    expect(
      await screen.findByRole("heading", { name: "Choose a new password" }),
    ).toBeInTheDocument();
    expect(screen.getByText("asha.k.4")).toBeInTheDocument();
    await waitFor(() => expect(router.state.location.hash).toBe(""));

    await user.type(screen.getByLabelText("New password"), NEW_PASSWORD);
    await user.type(screen.getByLabelText("Confirm password"), NEW_PASSWORD);
    await user.click(screen.getByRole("button", { name: "Save new password" }));

    expect(await screen.findByText("Your password is set")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/sign-in");
    expect(calls.used).toEqual([{ token: "tok1", password: NEW_PASSWORD }]);
  });

  it("shows the server's password rule on the field and keeps the link", async () => {
    fakeBackend();
    fakeLinks({ links: { tok1: RESET } });
    const { user } = renderApp("/reset-password#token=tok1");

    await user.type(await screen.findByLabelText("New password"), "short");
    await user.type(screen.getByLabelText("Confirm password"), "short");
    await user.click(screen.getByRole("button", { name: "Save new password" }));

    expect(
      await screen.findByText("Password must be at least 12 characters long."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save new password" })).toBeInTheDocument();
  });

  it("explains an expired link and offers a new one", async () => {
    fakeBackend();
    fakeLinks();
    renderApp("/reset-password#token=old");

    expect(
      await screen.findByRole("heading", { name: "This link can’t be used" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Send a new reset link" })).toHaveAttribute(
      "href",
      "/forgot-password",
    );
  });

  it("treats a missing token as unusable", async () => {
    fakeBackend();
    fakeLinks();
    renderApp("/reset-password");

    expect(
      await screen.findByRole("heading", { name: "This link can’t be used" }),
    ).toBeInTheDocument();
  });
});

describe("an invitation", () => {
  it("welcomes the person by username and sets up the account", async () => {
    fakeBackend();
    const calls = fakeLinks({
      links: {
        inv: { ...RESET, purpose: "invite", username: "ravi.m.9", email: "ravi.m.9@nexora.test" },
      },
    });
    const { user, container } = renderApp("/welcome#token=inv");

    expect(await screen.findByRole("heading", { name: "Welcome to NEXORA" })).toBeInTheDocument();
    expect(screen.getByText("ravi.m.9")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);

    await user.type(screen.getByLabelText("Password"), NEW_PASSWORD);
    await user.type(screen.getByLabelText("Confirm password"), NEW_PASSWORD);
    await user.click(screen.getByRole("button", { name: "Set password" }));

    expect(await screen.findByText("Your password is set")).toBeInTheDocument();
    expect(calls.used).toHaveLength(1);
  });

  it("says the password is set when someone else is signed in here", async () => {
    const admin = userWithRole("admin");
    fakeBackend({ signedInAs: admin });
    fakeLinks({ links: { inv: { ...RESET, purpose: "invite", username: "ravi.m.9" } } });
    const { user, router } = renderApp("/welcome#token=inv");

    await user.type(await screen.findByLabelText("Password"), NEW_PASSWORD);
    await user.type(screen.getByLabelText("Confirm password"), NEW_PASSWORD);
    await user.click(screen.getByRole("button", { name: "Set password" }));

    expect(
      await screen.findByRole("heading", { name: "Your password is set" }),
    ).toBeInTheDocument();
    expect(screen.getByText(admin.username)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sign out and continue" }));
    expect(await screen.findByText("Sign in with it now.")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/sign-in");
  });

  it("points an expired invitation to the administrator", async () => {
    fakeBackend();
    fakeLinks();
    renderApp("/welcome#token=gone");

    expect(
      await screen.findByText(/Ask your NEXORA administrator to send a new invitation/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Send a new reset link" })).not.toBeInTheDocument();
  });
});
