import { useSyncExternalStore } from "react";

/**
 * One clock for the whole page, ticking once a second only while some
 * component needs it. Sharing it keeps every running timer on screen in
 * step: a trace button and its panel never show different seconds.
 */
let now = Date.now();
let timer: ReturnType<typeof setInterval> | null = null;
const listeners = new Set<() => void>();

function tick() {
  now = Date.now();
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  if (!timer) {
    // Catch up at once when work starts, then keep time.
    setTimeout(tick, 0);
    timer = setInterval(tick, 1000);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && timer) {
      clearInterval(timer);
      timer = null;
    }
  };
}

const noSubscription = () => () => {};
const read = () => now;

/** The current time, updated every second while `active`; frozen
 * otherwise, so finished work renders no timers. */
export function useNow(active: boolean): number {
  return useSyncExternalStore(active ? subscribe : noSubscription, read, read);
}
