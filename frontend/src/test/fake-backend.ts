import { http, HttpResponse } from "msw";

import type { UserProfile } from "@/features/auth/session";
import { markToured } from "@/features/tour/toured";

import { NO_ALERTS } from "./fake-alerts";
import { server } from "./server";

interface Account {
  username: string;
  password: string;
  user: UserProfile;
}

export function apiError(
  status: number,
  code: string,
  message: string,
  headers: Record<string, string> = {},
) {
  return HttpResponse.json(
    { error: { code, message, request_id: `req-${status}` } },
    { status, headers },
  );
}

/**
 * The backend's auth API, in memory, behaving like the real one where
 * it matters: tokens are checked, logout and password change end the
 * session, refresh fails once the session has ended. Node's fetch has
 * no cookie jar, so "has a refresh cookie" is the `session` field.
 */
// The server's folder rules (backend/app/rag/access.py), for the fake
// GET /rag/folders.
const FOLDER_RULES: [string, string, string][] = [
  ["company", "internal", "knowledge:read"],
  ["employee_handbook", "internal", "knowledge:read"],
  ["hr", "internal", "knowledge:read"],
  ["it", "internal", "knowledge:read"],
  ["finance", "department", "finance:read"],
  ["sales", "department", "sales:read"],
  ["inventory", "department", "inventory:read"],
  ["procurement", "department", "operations:read"],
];

export function readableFolders(permissions: readonly string[]) {
  return FOLDER_RULES.filter(([, , permission]) => permissions.includes(permission)).map(
    ([folder, access_level, required_permission]) => ({
      folder,
      access_level,
      required_permission,
    }),
  );
}

export function fakeBackend({
  accounts = [],
  signedInAs = null,
  expiresIn = 900,
}: {
  accounts?: Account[];
  /** Start with a live session (a valid refresh cookie) for this user. */
  signedInAs?: UserProfile | null;
  /** Access token lifetime in seconds, as the API reports it. */
  expiresIn?: number;
} = {}) {
  const state = {
    session: signedInAs,
    validTokens: new Set<string>(),
    refreshCalls: 0,
    tokenCount: 0,
  };

  function issue(user: UserProfile) {
    state.tokenCount += 1;
    const token = `token-${state.tokenCount}`;
    state.validTokens.add(token);
    return HttpResponse.json({
      access_token: token,
      token_type: "bearer",
      expires_in: expiresIn,
      refresh_token: "ignored-by-browser-clients",
      refresh_expires_in: 604800,
      user,
    });
  }

  function caller(request: Request): UserProfile | null {
    const token = request.headers.get("Authorization")?.replace(/^Bearer /, "");
    return token && state.validTokens.has(token) ? state.session : null;
  }

  function endSession() {
    state.session = null;
    state.validTokens.clear();
  }

  // Everyone here has been shown around; tour tests forget it.
  for (const { user_id } of [
    ...accounts.map((entry) => entry.user),
    ...(signedInAs ? [signedInAs] : []),
  ]) {
    markToured(user_id);
  }

  const notAuthenticated = () => apiError(401, "unauthorized", "Not authenticated.");

  server.use(
    http.post("*/api/v1/auth/refresh", () => {
      state.refreshCalls += 1;
      return state.session
        ? issue(state.session)
        : apiError(401, "unauthorized", "Your session has ended. Please sign in again.");
    }),

    http.post("*/api/v1/auth/login", async ({ request }) => {
      const form = new URLSearchParams(await request.text());
      const name = form.get("username");
      const account = accounts.find(
        (entry) =>
          (entry.username === name || entry.user.email === name) &&
          entry.password === form.get("password"),
      );
      if (!account) return apiError(401, "unauthorized", "Incorrect username or password.");
      state.session = account.user;
      return issue(account.user);
    }),

    // Every screen's rail lists conversations; fakeChat() adds real ones.
    http.get("*/api/v1/conversations", ({ request }) =>
      caller(request) ? HttpResponse.json([]) : notAuthenticated(),
    ),

    // Every rail counts new alerts; alert tests use server.use().
    http.get("*/api/v1/insights/alerts", ({ request }) =>
      caller(request) ? HttpResponse.json(NO_ALERTS) : notAuthenticated(),
    ),

    // Tests that need people in the list use server.use().
    http.get("*/api/v1/admin/audit/users", ({ request }) =>
      caller(request) ? HttpResponse.json([]) : notAuthenticated(),
    ),

    http.get("*/api/v1/rag/folders", ({ request }) => {
      const user = caller(request);
      return user ? HttpResponse.json(readableFolders(user.permissions)) : notAuthenticated();
    }),

    http.get("*/api/v1/auth/me", ({ request }) => {
      const user = caller(request);
      return user ? HttpResponse.json(user) : notAuthenticated();
    }),

    http.post("*/api/v1/auth/logout", ({ request }) => {
      if (!caller(request)) return notAuthenticated();
      endSession();
      return new HttpResponse(null, { status: 204 });
    }),

    http.post("*/api/v1/auth/logout-all", ({ request }) => {
      if (!caller(request)) return notAuthenticated();
      endSession();
      return HttpResponse.json({ sessions_revoked: 3 });
    }),

    http.post("*/api/v1/auth/change-password", async ({ request }) => {
      const user = caller(request);
      if (!user) return notAuthenticated();
      const body = (await request.json()) as { current_password: string; new_password: string };
      const account = accounts.find((entry) => entry.user.user_id === user.user_id);
      if (!account || account.password !== body.current_password) {
        return apiError(400, "bad_request", "The current password is incorrect.");
      }
      if (body.new_password.length < 12) {
        return apiError(400, "bad_request", "Password must be at least 12 characters.");
      }
      account.password = body.new_password;
      endSession();
      return new HttpResponse(null, { status: 204 });
    }),
  );

  return {
    state,
    /** The server ends the session (revoked, expired, signed out
     * elsewhere): tokens and the refresh cookie stop working. */
    endSession,
    /** Every access token expires, as after 15 minutes; the session
     * itself stays valid, so a refresh works. */
    expireTokens: () => state.validTokens.clear(),
  };
}
