const SIGN_OUT_REASONS = [
  "signed-out",
  "signed-out-everywhere",
  "session-ended",
  "password-changed",
] as const;

export type SignOutReason = (typeof SIGN_OUT_REASONS)[number];

export interface SignInSearch {
  /** Where to go after signing in; checked by safeRedirect(). */
  redirect?: string;
  /** Why the last session ended, for the notice above the form. */
  reason?: SignOutReason;
}

function isReason(value: unknown): value is SignOutReason {
  return (SIGN_OUT_REASONS as readonly unknown[]).includes(value);
}

/**
 * The sign-in page's query string. The router validates with it, and
 * the page parses with it too, so its types never depend on the
 * router's inferred route types. Bad values are dropped.
 *
 * Plain code, not a zod schema: the router loads with the first page,
 * and zod would add about 60 KB to it for these two fields.
 */
export function parseSignInSearch(search: unknown): SignInSearch {
  if (typeof search !== "object" || search === null) return {};
  const { redirect, reason } = search as Record<string, unknown>;
  return {
    ...(typeof redirect === "string" ? { redirect } : {}),
    ...(isReason(reason) ? { reason } : {}),
  };
}
