import { useEffect, useState } from "react";

const ACTIVITY = ["pointermove", "pointerdown", "keydown", "scroll"] as const;

/** True once nothing has been pressed, moved or scrolled for `ms`.
 * Counts only while `active`. */
export function useIdle(ms: number, active: boolean): boolean {
  const [idle, setIdle] = useState(false);

  useEffect(() => {
    if (!active) return;
    let timer = setTimeout(() => setIdle(true), ms);
    const onActivity = () => {
      clearTimeout(timer);
      setIdle(false);
      timer = setTimeout(() => setIdle(true), ms);
    };
    for (const type of ACTIVITY) window.addEventListener(type, onActivity, { passive: true });
    return () => {
      clearTimeout(timer);
      setIdle(false);
      for (const type of ACTIVITY) window.removeEventListener(type, onActivity);
    };
  }, [ms, active]);

  return active && idle;
}
