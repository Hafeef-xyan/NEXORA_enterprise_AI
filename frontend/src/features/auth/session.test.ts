import { http, HttpResponse } from "msw";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { fakeBackend } from "@/test/fake-backend";
import { accountFor, TEST_PASSWORD, userWithRole } from "@/test/fixtures";
import { server } from "@/test/server";

import { session } from "./session";

const fin = userWithRole("fin");

describe("restoring the session on load", () => {
  it("signs in from the refresh cookie", async () => {
    fakeBackend({ signedInAs: fin });

    await session.restore();

    expect(session.getState()).toEqual({ status: "signed-in", user: fin });
  });

  it("is signed out, with nothing to announce, when there is no session", async () => {
    fakeBackend();

    await session.restore();

    expect(session.getState()).toEqual({ status: "signed-out", reason: null });
  });

  it("stays unknown, with the error, when the API cannot be reached", async () => {
    server.use(http.post("*/api/v1/auth/refresh", () => HttpResponse.error()));

    await session.restore();

    const state = session.getState();
    expect(state.status).toBe("unknown");
    expect(state.status === "unknown" && state.error?.code).toBe("network_error");
  });

  it("does not ask an unreachable API again until told to retry", async () => {
    let calls = 0;
    server.use(
      http.post("*/api/v1/auth/refresh", () => {
        calls += 1;
        return HttpResponse.error();
      }),
    );

    await session.restore();
    await session.restore();
    expect(calls).toBe(1);

    fakeBackend({ signedInAs: fin });
    await session.retry();
    expect(session.getState()).toEqual({ status: "signed-in", user: fin });
  });

  it("refreshes once when restore runs twice at once (React strict mode, router guards)", async () => {
    // A second refresh would reuse the single-use token and end the session.
    const backend = fakeBackend({ signedInAs: fin });

    await Promise.all([session.restore(), session.restore(), session.restore()]);

    expect(backend.state.refreshCalls).toBe(1);
  });
});

describe("authenticated requests", () => {
  it("sends the access token", async () => {
    fakeBackend({ signedInAs: fin });
    await session.restore();

    await expect(unwrap(api.GET("/api/v1/auth/me"))).resolves.toEqual(fin);
  });

  it("refreshes an expired token once and replays the request", async () => {
    const backend = fakeBackend({ signedInAs: fin });
    await session.restore();
    backend.expireTokens();

    await expect(unwrap(api.GET("/api/v1/auth/me"))).resolves.toEqual(fin);
    expect(backend.state.refreshCalls).toBe(2); // restore + one recovery
  });

  it("shares one refresh between requests that fail together", async () => {
    const backend = fakeBackend({ signedInAs: fin });
    await session.restore();
    backend.expireTokens();

    const results = await Promise.all([
      unwrap(api.GET("/api/v1/auth/me")),
      unwrap(api.GET("/api/v1/auth/me")),
      unwrap(api.GET("/api/v1/auth/me")),
    ]);

    expect(results).toEqual([fin, fin, fin]);
    expect(backend.state.refreshCalls).toBe(2);
  });

  it("refreshes before a request when the token is about to expire", async () => {
    // 30 s left is inside the 60 s early-refresh window.
    const backend = fakeBackend({ signedInAs: fin, expiresIn: 30 });
    await session.restore();

    await unwrap(api.GET("/api/v1/auth/me"));

    expect(backend.state.refreshCalls).toBe(2);
  });

  it("ends the session when the server has ended it", async () => {
    const backend = fakeBackend({ signedInAs: fin });
    await session.restore();
    backend.endSession();

    const error = await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 401 });
    expect(session.getState()).toEqual({ status: "signed-out", reason: "session-ended" });
  });

  it("sends no token once signed out", async () => {
    fakeBackend();
    await session.restore();

    const error = await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e);

    expect(error).toMatchObject({ status: 401, code: "unauthorized" });
  });
});

describe("signing in and out", () => {
  it("signs in with a username and password", async () => {
    fakeBackend({ accounts: [accountFor(fin)] });

    await session.signIn(fin.username, TEST_PASSWORD);

    expect(session.getState()).toEqual({ status: "signed-in", user: fin });
  });

  it("rejects a wrong password with the API's message", async () => {
    fakeBackend({ accounts: [accountFor(fin)] });

    await expect(session.signIn(fin.username, "wrong")).rejects.toMatchObject({
      status: 401,
      message: "Incorrect username or password.",
    });
  });

  it("signs out this device", async () => {
    const backend = fakeBackend({ signedInAs: fin });
    await session.restore();

    await session.signOut();

    expect(session.getState()).toEqual({ status: "signed-out", reason: "signed-out" });
    expect(backend.state.session).toBeNull();
  });

  it("counts an already-ended session as signed out", async () => {
    const backend = fakeBackend({ signedInAs: fin });
    await session.restore();
    backend.endSession();

    await session.signOut();

    expect(session.getState()).toMatchObject({ status: "signed-out" });
  });

  it("keeps the session when signing out fails for another reason", async () => {
    fakeBackend({ signedInAs: fin });
    await session.restore();
    server.use(http.post("*/api/v1/auth/logout", () => HttpResponse.error()));

    await expect(session.signOut()).rejects.toMatchObject({ code: "network_error" });
    expect(session.getState()).toMatchObject({ status: "signed-in" });
  });

  it("signs out every device", async () => {
    fakeBackend({ signedInAs: fin });
    await session.restore();

    await expect(session.signOutEverywhere()).resolves.toBe(3);
    expect(session.getState()).toEqual({ status: "signed-out", reason: "signed-out-everywhere" });
  });

  it("ends the session after a password change", async () => {
    fakeBackend({ accounts: [accountFor(fin)] });
    await session.signIn(fin.username, TEST_PASSWORD);

    await session.changePassword(TEST_PASSWORD, "a-brand-new-password");

    expect(session.getState()).toEqual({ status: "signed-out", reason: "password-changed" });
  });
});
