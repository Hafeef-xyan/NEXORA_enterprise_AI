/** Small notes kept in this browser ("saw the tour"). Where storage is
 * blocked they last for this visit. */
const thisVisit = new Map<string, string>();

export function remembered(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return thisVisit.get(key) ?? null;
  }
}

export function remember(key: string, value: string) {
  thisVisit.set(key, value);
  try {
    localStorage.setItem(key, value);
  } catch {
    // Kept in `thisVisit`.
  }
}
