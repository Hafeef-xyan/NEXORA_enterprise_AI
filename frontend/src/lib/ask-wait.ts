import { useSyncExternalStore } from "react";

import { useNow } from "@/lib/useNow";

/**
 * When the server will next accept a question, after a 429.
 *
 * The assistant and document search share one rate limit on the
 * server, and so does every tab of the same person. So the wait is
 * shared too: it is kept in localStorage, and other tabs hear about it
 * through the storage event.
 */
const KEY = "nexora.ask-wait-until";

const listeners = new Set<() => void>();
let until: number | null = readStored();

function readStored(): number | null {
  try {
    const value = Number(window.localStorage.getItem(KEY));
    return Number.isFinite(value) && value > Date.now() ? value : null;
  } catch {
    return null;
  }
}

function notify(): void {
  for (const listener of listeners) listener();
}

/** Start (or lengthen) the wait from the server's Retry-After. */
export function waitFor(seconds: number): void {
  until = Math.max(until ?? 0, Date.now() + seconds * 1000);
  try {
    window.localStorage.setItem(KEY, String(until));
  } catch {
    // Private mode or storage full: the wait still applies in this tab.
  }
  notify();
}

/** Tests: forget any wait. */
export function clearWait(): void {
  until = null;
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    // Nothing stored.
  }
  notify();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const getUntil = (): number | null => until;

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key !== KEY) return;
    until = readStored();
    notify();
  });
}

/** Seconds until another question is accepted; 0 when there's no wait. */
export function useAskWait(): number {
  const waitUntil = useSyncExternalStore(subscribe, getUntil, getUntil);
  const now = useNow(waitUntil !== null);
  if (waitUntil === null) return 0;
  return Math.max(0, Math.ceil((waitUntil - now) / 1000));
}
