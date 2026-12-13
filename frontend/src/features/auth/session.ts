/**
 * The signed-in session, kept outside React so the API client, the
 * router guards and components all read the same state.
 *
 * - The access token (15 minutes) lives in memory only. The refresh
 *   token stays in the httpOnly cookie the backend sets on
 *   /api/v1/auth; the copy in the response body is ignored.
 * - On load, one refresh restores the session from that cookie.
 * - Refresh tokens are single-use and the backend ends the whole
 *   session when one is reused, so refreshes never overlap: one shared
 *   promise inside a tab, a Web Lock across tabs.
 * - Signing out in one tab signs out every tab (BroadcastChannel).
 */
import { api, setAuthBridge, unwrap, type Schema } from "@/lib/api/client";
import { ApiError, toApiError } from "@/lib/api/errors";

export type UserProfile = Schema<"UserProfile">;
type TokenResponse = Schema<"TokenResponse">;

/** Why the session ended; the sign-in page says so. */
export type SignOutReason =
  "signed-out" | "signed-out-everywhere" | "session-ended" | "password-changed";

export type SessionState =
  /** Before the first refresh has answered. `error` when it failed for
   * a reason other than "no session" (API unreachable). */
  | { status: "unknown"; error: ApiError | null }
  | { status: "signed-in"; user: UserProfile }
  | { status: "signed-out"; reason: SignOutReason | null };

type Listener = () => void;

type Message = { type: "signed-in" } | { type: "signed-out"; reason: SignOutReason };

// Refresh this long before the token expires, so a request (or a
// stream that runs for a minute) never starts with a dying token.
const EARLY_REFRESH_MS = 60_000;
const LOCK_NAME = "nexora.auth.refresh";
const CHANNEL_NAME = "nexora.auth";

class Session {
  private state: SessionState = { status: "unknown", error: null };
  private token: { value: string; expiresAt: number } | null = null;
  private refreshing: Promise<string | null> | null = null;
  private readonly listeners = new Set<Listener>();
  private readonly channel: BroadcastChannel | null =
    typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(CHANNEL_NAME);

  constructor() {
    this.channel?.addEventListener("message", (event: MessageEvent<Message>) => {
      this.onMessage(event.data);
    });
  }

  getState = (): SessionState => this.state;

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** Restore the session from the refresh cookie, once. Safe to call
   * repeatedly (router guards, React strict mode): later calls share
   * the first refresh, and do nothing once it has answered. After a
   * failure it waits for retry(), so an unreachable API is not asked
   * again on every route change. */
  async restore(): Promise<void> {
    if (this.state.status !== "unknown" || this.state.error) return;
    try {
      await this.refresh();
    } catch (error) {
      this.setState({ status: "unknown", error: toApiError(error) });
    }
  }

  /** Try restoring again after a failure (the "Try again" button). */
  async retry(): Promise<void> {
    if (this.state.status !== "unknown") return;
    this.state = { status: "unknown", error: null };
    await this.restore();
  }

  async signIn(username: string, password: string): Promise<void> {
    const result = await unwrap(
      api.POST("/api/v1/auth/login", {
        body: { username, password, scope: "" },
        bodySerializer: (body) => new URLSearchParams(body as Record<string, string>),
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
      }),
    );
    this.accept(result);
    this.post({ type: "signed-in" });
  }

  /** Sign out this device. A 401 means the session had already ended,
   * which is the outcome wanted. */
  async signOut(): Promise<void> {
    try {
      await unwrap(api.POST("/api/v1/auth/logout"));
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error;
    }
    this.end("signed-out");
  }

  /** End every session of this user, this one included. Returns how
   * many sessions the server ended. */
  async signOutEverywhere(): Promise<number> {
    const result = await unwrap(api.POST("/api/v1/auth/logout-all"));
    this.end("signed-out-everywhere");
    return result.sessions_revoked;
  }

  /** The server ends every session on success, this one included. */
  async changePassword(currentPassword: string, newPassword: string): Promise<void> {
    await unwrap(
      api.POST("/api/v1/auth/change-password", {
        body: { current_password: currentPassword, new_password: newPassword },
      }),
    );
    this.end("password-changed");
  }

  /** For the API client: a token with time left, refreshing if needed. */
  async accessToken(): Promise<string | null> {
    if (this.state.status !== "signed-in" || !this.token) return null;
    if (this.token.expiresAt - Date.now() > EARLY_REFRESH_MS) return this.token.value;
    return this.refresh();
  }

  /** For the API client, after a 401: if another request has already
   * replaced the rejected token, use the new one; otherwise refresh. */
  async recover(rejected: string): Promise<string | null> {
    if (this.state.status !== "signed-in") return null;
    if (this.token && this.token.value !== rejected) return this.token.value;
    return this.refresh();
  }

  /** Forget everything; tests only. */
  reset(): void {
    this.token = null;
    this.refreshing = null;
    this.state = { status: "unknown", error: null };
    this.listeners.clear();
  }

  /** One refresh at a time: callers during a refresh share it. Resolves
   * to the new token, or null when the session has ended; throws when
   * the API could not be reached (the session may still be valid). */
  private refresh(): Promise<string | null> {
    this.refreshing ??= withLock(async () => {
      try {
        const result = await unwrap(api.POST("/api/v1/auth/refresh"));
        this.accept(result);
        return result.access_token;
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          // Only a live session "ends". No session at start-up, or none
          // to pick up from another tab, is nothing to announce.
          if (this.state.status === "signed-in") this.end("session-ended");
          else if (this.state.status === "unknown") this.setSignedOut(null);
          return null;
        }
        throw error;
      }
    }).finally(() => {
      this.refreshing = null;
    });
    return this.refreshing;
  }

  private accept(result: TokenResponse): void {
    this.token = {
      value: result.access_token,
      expiresAt: Date.now() + result.expires_in * 1000,
    };
    this.setState({ status: "signed-in", user: result.user });
  }

  private end(reason: SignOutReason): void {
    this.setSignedOut(reason);
    this.post({ type: "signed-out", reason });
  }

  private setSignedOut(reason: SignOutReason | null): void {
    this.token = null;
    this.setState({ status: "signed-out", reason });
  }

  private onMessage(message: Message): void {
    if (message.type === "signed-out" && this.state.status === "signed-in") {
      this.setSignedOut(message.reason);
    } else if (message.type === "signed-in" && this.state.status !== "signed-in") {
      // Another tab signed in: pick up its session from the cookie.
      this.refresh().catch(() => {});
    }
  }

  private post(message: Message): void {
    this.channel?.postMessage(message);
  }

  private setState(next: SessionState): void {
    this.state = next;
    for (const listener of this.listeners) listener();
  }
}

/** Run `task` while holding the cross-tab refresh lock, where the
 * browser supports Web Locks; otherwise just run it. */
function withLock<T>(task: () => Promise<T>): Promise<T> {
  const locks = globalThis.navigator?.locks;
  // The lock resolves to the task's own result; .then() flattens the
  // Promise<Promise<T>> that LockManager's types describe.
  return locks ? locks.request(LOCK_NAME, task).then((result) => result) : task();
}

export const session = new Session();

setAuthBridge({
  accessToken: () => session.accessToken(),
  recover: (rejected) => session.recover(rejected),
});
