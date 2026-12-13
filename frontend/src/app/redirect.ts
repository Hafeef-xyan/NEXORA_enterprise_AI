/**
 * The page to open after signing in, from the ?redirect= parameter.
 * Only a page of this app is accepted. The target is resolved the way
 * the browser would resolve it, so tricks a prefix check misses
 * ("//evil.com", "/\evil.com", "/<tab>/evil.com") fall back to the
 * home page: a crafted sign-in link cannot send people to another site.
 */
export function safeRedirect(target: string | undefined | null): string {
  if (!target?.startsWith("/")) return "/";

  const origin = globalThis.location.origin;
  let url: URL;
  try {
    url = new URL(target, origin);
  } catch {
    return "/";
  }
  if (url.origin !== origin) return "/";

  // Never loop back to the sign-in page itself.
  if (url.pathname === "/sign-in") return "/";
  return `${url.pathname}${url.search}${url.hash}`;
}
