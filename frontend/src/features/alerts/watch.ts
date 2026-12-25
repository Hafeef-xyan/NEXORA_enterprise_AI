/**
 * What this person wants watched, kept in this browser per person: the
 * rules turned off, the low-stock level, what they have seen and what
 * they put off. The server decides what they may see (GET
 * /insights/alerts); this only hides some of it.
 */
import { useMemo, useSyncExternalStore } from "react";

import { remember, remembered } from "@/lib/remembered";

import type { AlertRule } from "./alerts";

export const LOW_STOCK_LEVELS = [25, 50, 100] as const;

export interface Watch {
  off: AlertRule[];
  lowStock: number;
  /** Ids of the records already seen, per rule. */
  seen: Partial<Record<AlertRule, number[]>>;
  /** When each put-off rule comes back, in milliseconds. */
  snoozed: Partial<Record<AlertRule, number>>;
}

const DEFAULTS: Watch = { off: [], lowStock: 50, seen: {}, snoozed: {} };

export const watchKey = (userId: string) => `nexora.watch.${userId}`;

function parse(saved: string | null): Watch {
  try {
    const value = JSON.parse(saved ?? "{}") as Partial<Watch>;
    const watch = { ...DEFAULTS, ...value };
    const known = LOW_STOCK_LEVELS.some((level) => level === watch.lowStock);
    return Array.isArray(watch.off) && known ? watch : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  // Another tab changed it.
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

export function changeWatch(userId: string, change: (watch: Watch) => Partial<Watch>) {
  const watch = parse(remembered(watchKey(userId)));
  remember(watchKey(userId), JSON.stringify({ ...watch, ...change(watch) }));
  for (const listener of listeners) listener();
}

export function useWatch(userId: string): Watch {
  const saved = useSyncExternalStore(subscribe, () => remembered(watchKey(userId)));
  return useMemo(() => parse(saved), [saved]);
}
