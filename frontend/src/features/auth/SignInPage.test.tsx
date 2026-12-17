import { act, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { api, unwrap } from "@/lib/api/client";
import { axeViolations } from "@/test/axe";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { accountFor, TEST_PASSWORD, userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

const fin = userWithRole("fin");

async function signIn(
  user: ReturnType<typeof renderApp>["user"],
  username: string,
  password: string,
) {
  await user.type(await screen.findByLabelText("Username or email"), username);
  await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("signing in", () => {
  it("sends a signed-out visitor to sign in, then back where they were going", async () => {
    fakeBackend({ accounts: [accountFor(fin)] });
    const { user, router } = renderApp("/account");

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(router.state.location.search).toEqual({ redirect: "/account" });

    await signIn(user, fin.username, TEST_PASSWORD);

    expect(await screen.findByRole("heading", { name: "Account", level: 1 })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/account");
  });

  it("signs in with an email address too", async () => {
    fakeBackend({ accounts: [accountFor(fin)] });
    const { user } = renderApp("/sign-in");

    await signIn(user, fin.email, TEST_PASSWORD);

    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });

  it("ignores a redirect to another site", async () => {
    fakeBackend({ accounts: [accountFor(fin)] });
    const { user, router } = renderApp("/sign-in?redirect=%2F%2Fevil.example");

    await signIn(user, fin.username, TEST_PASSWORD);

    await screen.findByRole("navigation", { name: "Main" });
    expect(router.state.location.pathname).toBe("/");
  });

  it("says when the username or password is wrong, and clears the password", async () => {
    fakeBackend({ accounts: [accountFor(fin)] });
    const { user } = renderApp("/sign-in");

    await signIn(user, fin.username, "not-the-password");

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect username or password.");
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(screen.getByLabelText("Password")).toHaveFocus();
  });

  it("asks for both fields before calling the API", async () => {
    fakeBackend();
    const { user } = renderApp("/sign-in");

    await user.click(await screen.findByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Enter your username or email.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(screen.getByLabelText("Username or email")).toHaveAttribute("aria-invalid", "true");
  });

  it("counts down a lockout and blocks the button until it is over", async () => {
    fakeBackend();
    server.use(
      http.post("*/api/v1/auth/login", () =>
        apiError(429, "rate_limited", "Too many failed sign-in attempts. Please try again later.", {
          "Retry-After": "2",
        }),
      ),
    );
    const { user } = renderApp("/sign-in");

    await signIn(user, fin.username, "guess");

    expect(await screen.findByText("Too many failed sign-in attempts")).toBeInTheDocument();
    expect(screen.getByText("0:02")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();

    await act(() => new Promise((resolve) => setTimeout(resolve, 2300)));

    expect(screen.queryByText("Too many failed sign-in attempts")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("says so when NEXORA cannot be reached", async () => {
    fakeBackend();
    server.use(http.post("*/api/v1/auth/login", () => HttpResponse.error()));
    const { user } = renderApp("/sign-in");

    await signIn(user, fin.username, TEST_PASSWORD);

    expect(await screen.findByText("Can’t reach NEXORA")).toBeInTheDocument();
  });

  it("has no accessibility violations", async () => {
    fakeBackend();
    renderApp("/sign-in");
    await screen.findByRole("heading", { name: "Sign in" });

    expect(await axeViolations()).toEqual([]);
  });
});

describe("when a session ends", () => {
  it("returns to sign-in with a notice, and back to the same page after", async () => {
    const backend = fakeBackend({ signedInAs: fin, accounts: [accountFor(fin)] });
    const { user, router } = renderApp("/account");
    await screen.findByRole("heading", { name: "Account", level: 1 });

    // The server ends the session (expired, revoked elsewhere); the next
    // request finds out.
    backend.endSession();
    await act(() => unwrap(api.GET("/api/v1/auth/me")).catch(() => {}));

    expect(await screen.findByText("Your session has ended")).toBeInTheDocument();
    expect(router.state.location.search).toEqual({
      redirect: "/account",
      reason: "session-ended",
    });

    await signIn(user, fin.username, TEST_PASSWORD);
    expect(await screen.findByRole("heading", { name: "Account", level: 1 })).toBeInTheDocument();
  });

  it("says the person is signed out after they sign out", async () => {
    fakeBackend({ signedInAs: fin });
    const errors = vi.spyOn(console, "error");
    const { user, router } = renderApp("/");

    await user.click(await screen.findByRole("button", { name: /account menu/i }));
    await user.click(await screen.findByRole("menuitem", { name: "Sign out" }));

    expect(await screen.findByText("You’re signed out.")).toBeInTheDocument();
    // A deliberate sign-out starts fresh next time.
    expect(router.state.location.search).toEqual({ reason: "signed-out" });
    // The signed-in screens weren't rendered without a user on the way.
    expect(errors.mock.calls.flat().join(" ")).not.toMatch(/useUser\(\)/);
    errors.mockRestore();
  });
});
