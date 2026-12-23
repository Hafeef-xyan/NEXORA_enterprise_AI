import { useEffect, type RefObject } from "react";

/** How far her pupils travel, in the drawing's own units. */
const REACH = 5;

/** Dottie's eyes follow a mouse. Written straight to the drawing, so
 * moving the pointer renders nothing. Off for touch and for people who
 * ask for less motion. */
export function useGaze(ref: RefObject<SVGSVGElement | null>): void {
  useEffect(() => {
    if (!window.matchMedia("(pointer: fine) and (prefers-reduced-motion: no-preference)").matches) {
      return;
    }
    let frame = 0;
    const onMove = (event: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const svg = ref.current;
        if (!svg) return;
        const box = svg.getBoundingClientRect();
        const dx = event.clientX - (box.left + box.width / 2);
        const dy = event.clientY - (box.top + box.height / 2);
        const distance = Math.hypot(dx, dy) || 1;
        svg.style.setProperty("--look-x", `${((dx / distance) * REACH).toFixed(1)}px`);
        svg.style.setProperty("--look-y", `${((dy / distance) * REACH).toFixed(1)}px`);
      });
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
    };
  }, [ref]);
}
