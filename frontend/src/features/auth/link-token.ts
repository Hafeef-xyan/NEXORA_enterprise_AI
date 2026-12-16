/**
 * The token of a reset or invitation link. Emails put it in the URL
 * fragment (#token=...), which browsers never send to a server. The
 * page reads it once and then drops the fragment from the address, so
 * the token doesn't stay in history or get copied with the address.
 */
export function linkToken(hash: string): string | null {
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  return params.get("token")?.trim() || null;
}
