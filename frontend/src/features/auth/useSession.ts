import { useSyncExternalStore } from "react";

import { session, type SessionState, type UserProfile } from "./session";

export function useSession(): SessionState {
  return useSyncExternalStore(session.subscribe, session.getState);
}

/** The signed-in user. Only for screens inside the app shell, which
 * the router opens only after sign-in. */
export function useUser(): UserProfile {
  const state = useSession();
  if (state.status !== "signed-in") {
    throw new Error("useUser() was called outside a signed-in screen.");
  }
  return state.user;
}
