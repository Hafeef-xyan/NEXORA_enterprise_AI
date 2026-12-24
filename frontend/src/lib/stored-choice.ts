import { useSyncExternalStore } from "react";

export interface StoredChoice<Value extends string> {
  set: (value: Value) => void;
  use: () => Value;
}

/** One of a few values, kept in this browser and shared by every part
 * of the app (and every tab) that uses it. */
export function storedChoice<Value extends string>(
  key: string,
  values: readonly Value[],
  fallback: Value,
): StoredChoice<Value> {
  const listeners = new Set<() => void>();
  /** Used only when storage is blocked: the choice lasts for this visit. */
  let unsaved = fallback;

  function read(): Value {
    try {
      const saved = localStorage.getItem(key);
      return values.find((value) => value === saved) ?? fallback;
    } catch {
      return unsaved;
    }
  }

  function subscribe(listener: () => void): () => void {
    listeners.add(listener);
    // Another tab changed it.
    window.addEventListener("storage", listener);
    return () => {
      listeners.delete(listener);
      window.removeEventListener("storage", listener);
    };
  }

  return {
    set(value) {
      unsaved = value;
      try {
        localStorage.setItem(key, value);
      } catch {
        // Kept in `unsaved`.
      }
      for (const listener of listeners) listener();
    },
    use: () => useSyncExternalStore(subscribe, read),
  };
}
