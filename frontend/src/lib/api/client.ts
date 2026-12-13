import createClient from "openapi-fetch";

import { apiErrorFromResponse, isAbortError, toApiError } from "./errors";
import type { components, paths } from "./schema";

/** A request or response schema of the API, by name. */
export type Schema<Name extends keyof components["schemas"]> = components["schemas"][Name];

/**
 * The app's own origin by default: in development Vite proxies /api to
 * the backend, so the app and the API share one origin. Set
 * VITE_API_BASE_URL when the API is served from another origin (it
 * must then be in the backend's CORS_ORIGINS). Always absolute, since
 * openapi-fetch builds a Request, which outside browsers rejects a
 * relative URL.
 */
export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL || globalThis.location.origin;

/**
 * How the client gets bearer tokens, without importing the session
 * (the session itself calls the API through this client). Set once by
 * features/auth/session.ts.
 */
export interface AuthBridge {
  /** A token that stays valid for a while (refreshed first if close to
   * expiry), or null when signed out. */
  accessToken(): Promise<string | null>;
  /** After a 401 for a request sent with `rejected`: a fresh token to
   * replay it with, or null when the session has ended. */
  recover(rejected: string): Promise<string | null>;
}

let authBridge: AuthBridge | null = null;

export function setAuthBridge(bridge: AuthBridge | null): void {
  authBridge = bridge;
}

// The calls that manage the session: they never carry a bearer token
// and are never replayed.
const SESSION_PATHS = new Set(["/api/v1/auth/login", "/api/v1/auth/refresh"]);

/**
 * fetch with the session's bearer token. A 401 (expired or revoked
 * token) gets one refresh, shared with every other request that failed
 * at the same time, then one replay; a second 401 is returned as is.
 *
 * globalThis.fetch is looked up on each call, not captured once, so
 * tests can stub it.
 */
export async function authFetch(request: Request): Promise<Response> {
  const bridge = authBridge;
  if (!bridge || SESSION_PATHS.has(new URL(request.url).pathname)) {
    return globalThis.fetch(request);
  }

  const token = await bridge.accessToken();
  if (!token) return globalThis.fetch(request);

  // Clone before sending: a sent request's body cannot be read again.
  const replay = request.clone();
  request.headers.set("Authorization", `Bearer ${token}`);
  const response = await globalThis.fetch(request);
  if (response.status !== 401) return response;

  const fresh = await bridge.recover(token);
  if (!fresh) return response;
  replay.headers.set("Authorization", `Bearer ${fresh}`);
  return globalThis.fetch(replay);
}

/**
 * Typed client: paths, parameters and bodies come from the backend's
 * OpenAPI schema (npm run api:sync). credentials "include" sends the
 * refresh cookie when the API is on another origin too; the cookie's
 * path limits it to /api/v1/auth either way.
 */
export const api = createClient<paths>({
  baseUrl: API_BASE_URL,
  credentials: "include",
  fetch: authFetch,
});

/**
 * The data of a typed call, or a thrown ApiError. Lets screens (and
 * TanStack Query) treat every failure the same way:
 *
 *   const me = await unwrap(api.GET("/api/v1/auth/me"));
 */
export async function unwrap<T>(
  pending: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result: { data?: T; error?: unknown; response: Response };
  try {
    result = await pending;
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw toApiError(error);
  }

  if (!result.response.ok) throw apiErrorFromResponse(result.response, result.error);
  return result.data as T;
}
