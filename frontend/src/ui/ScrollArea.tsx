import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { cx } from "@/lib/cx";

/**
 * A box that scrolls sideways when its content is wider than it is.
 * While it does, it is a named region in the tab order, so keyboard
 * users can scroll it with the arrow keys (WCAG 2.1.1). While it
 * doesn't, it adds no tab stop.
 */
export function ScrollArea({
  label,
  className,
  children,
}: {
  /** The region's name, said when it takes focus. */
  label: string;
  className?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = useState(false);

  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const check = () => setScrolls(element.scrollWidth > element.clientWidth + 1);
    check();
    // The box and its content both change size: a resize, or rows arriving.
    const observer = new ResizeObserver(check);
    observer.observe(element);
    for (const child of Array.from(element.children)) observer.observe(child);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      {...(scrolls ? { tabIndex: 0, role: "region", "aria-label": label } : {})}
      className={cx(
        "overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
        className,
      )}
    >
      {children}
    </div>
  );
}
