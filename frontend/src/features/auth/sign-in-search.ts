import { z } from "zod";

const SIGN_OUT_REASONS = [
  "signed-out",
  "signed-out-everywhere",
  "session-ended",
  "password-changed",
] as const;

/** The sign-in page's query string. The router validates with it, and
 * the page parses with it too, so its types never depend on the
 * router's inferred route types. Bad values become undefined. */
export const signInSearch = z.object({
  /** Where to go after signing in; checked by safeRedirect(). */
  redirect: z.string().optional().catch(undefined),
  /** Why the last session ended, for the notice above the form. */
  reason: z.enum(SIGN_OUT_REASONS).optional().catch(undefined),
});

export type SignInSearch = z.infer<typeof signInSearch>;
