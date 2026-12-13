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
 * Typed client: paths, parameters and bodies come from the backend's
 * OpenAPI schema (npm run api:sync). Auth is added in F1 as a
 * middleware (api.use).
 *
 * fetch is looked up on each call, not captured once, so tests can
 * stub globalThis.fetch.
 */
export const api = createClient<paths>({
  baseUrl: API_BASE_URL,
  fetch: (request) => globalThis.fetch(request),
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
