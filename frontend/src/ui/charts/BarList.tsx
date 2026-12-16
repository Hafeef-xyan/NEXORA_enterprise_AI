import { useState, type ReactNode } from "react";

import { cx } from "@/lib/cx";

export interface BarRow {
  key: string;
  label: string;
  value: number;
  /** At the bar's end: "27", "24 s". */
  valueLabel: string;
  /** A background utility, e.g. "bg-agent-sales". */
  barClass: string;
  /** Shown on hover and focus. */
  tooltip?: ReactNode;
  /** The row's details in words, for screen readers. */
  description?: string;
}

/**
 * Horizontal bars, one named row each, on one baseline: the value sits
 * at the bar's end. Rows keep the order given.
 */
export function BarList({ label, rows }: { label: string; rows: BarRow[] }) {
  const [active, setActive] = useState<string | null>(null);
  const max = Math.max(0, ...rows.map((row) => row.value));

  return (
    // Sized by its own width, not the screen's: on a narrow card each
    // label sits above its bar, so the bar keeps room to show its length.
    <ul aria-label={label} className="@container flex flex-col">
      {rows.map((row) => {
        const share = max > 0 ? (row.value / max) * 100 : 0;
        const open = active === row.key && row.tooltip;
        return (
          <li
            key={row.key}
            tabIndex={row.tooltip ? 0 : undefined}
            aria-label={row.description ?? `${row.label}: ${row.valueLabel}`}
            onPointerEnter={() => setActive(row.key)}
            onPointerLeave={() => setActive((current) => (current === row.key ? null : current))}
            onFocus={() => setActive(row.key)}
            onBlur={() => setActive(null)}
            className={cx(
              "relative grid grid-cols-1 items-center gap-x-3 gap-y-1 rounded-sm px-1 py-1.5",
              "@sm:grid-cols-[minmax(5.5rem,9rem)_minmax(0,1fr)]",
              "focus-visible:outline-2 focus-visible:outline-focus",
              active === row.key && "bg-sunk",
            )}
          >
            <span className="truncate text-ui text-ink-2">{row.label}</span>
            <span className="flex min-w-0 items-center pr-16">
              <span
                aria-hidden
                className={cx("h-3 shrink-0 rounded-r-[4px]", row.barClass)}
                style={{ width: `${share}%` }}
              />
              <span
                aria-hidden
                className="ml-2 shrink-0 text-label font-medium tabular-nums text-ink"
              >
                {row.valueLabel}
              </span>
            </span>
            {open && (
              <div
                aria-hidden
                className="pointer-events-none absolute bottom-full left-1/3 z-10 mb-1 rounded-md bg-surface px-3 py-2 shadow-float"
              >
                {row.tooltip}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
