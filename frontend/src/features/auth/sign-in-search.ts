const SIGN_IN_REASONS = [
  "signed-out",
  "signed-out-everywhere",
  "session-ended",
  "password-changed",
  // A password chosen through a reset or invitation link.
  "password-set",
] as const;

/** Why the sign-in page opened: a session ended, or a password was set. */
export type SignInReason = (typeof SIGN_IN_REASONS)[number];

export interface SignInSearch {
  /** Where to go after signing in; checked by safeRedirect(). */
  redirect?: string;
  /** Why the page opened, for the notice above the form. */
  reason?: SignInReason;
}

function isReason(value: unknown): value is SignInReason {
  return (SIGN_IN_REASONS as readonly unknown[]).includes(value);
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
