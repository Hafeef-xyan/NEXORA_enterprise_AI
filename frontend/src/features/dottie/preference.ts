import { useSyncExternalStore } from "react";

/** How much of Dottie to show: all of her, only her face beside the
 * question box (and still), or nothing. */
export type DottieMode = "full" | "quiet" | "off";

export const DOTTIE_STORAGE_KEY = "nexora.dottie";

const listeners = new Set<() => void>();
/** Used only when storage is blocked: the choice lasts for this visit. */
let unsaved: DottieMode = "full";

function read(): DottieMode {
  try {
    const value = localStorage.getItem(DOTTIE_STORAGE_KEY);
    return value === "quiet" || value === "off" ? value : "full";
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

export function setDottieMode(mode: DottieMode): void {
  unsaved = mode;
  try {
    localStorage.setItem(DOTTIE_STORAGE_KEY, mode);
  } catch {
    // Kept in `unsaved`.
  }
  for (const listener of listeners) listener();
}

export function useDottieMode(): DottieMode {
  return useSyncExternalStore(subscribe, read);
}
