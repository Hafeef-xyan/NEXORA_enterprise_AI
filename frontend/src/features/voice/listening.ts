import { useSyncExternalStore } from "react";

/** Whether the microphone is on, for the rest of the screen (Dottie). */
const listeners = new Set<() => void>();
let listening = false;

export function setListening(next: boolean) {
  if (listening === next) return;
  listening = next;
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export const useListening = () => useSyncExternalStore(subscribe, () => listening);
