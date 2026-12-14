import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

/** A headline number: label, value, and a line of context. */
export function StatTile({
  label,
  value,
  detail,
  children,
  className,
}: {
  label: string;
  value: string;
  detail?: ReactNode;
  /** Below the detail: a meter or a link. */
  children?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cx(
        "flex min-w-0 flex-col gap-1 rounded-lg border border-rule bg-surface p-4",
        className,
      )}
    >
      <dt className="text-label font-medium text-ink-3">{label}</dt>
      {/* Proportional figures: tabular digits look loose at this size. */}
      <dd className="font-display text-heading font-semibold text-ink">{value}</dd>
      {detail && <dd className="text-label text-ink-2">{detail}</dd>}
      {children && <dd className="mt-1">{children}</dd>}
    </div>
  );
}

/** One share of a whole: the fill on a lighter track of its own hue. */
export function Meter({
  value,
  label,
  fillClass,
  trackClass,
}: {
  /** 0 to 1. */
  value: number;
  label: string;
  fillClass: string;
  trackClass: string;
}) {
  const percent = Math.round(Math.min(1, Math.max(0, value)) * 100);
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      aria-valuetext={`${percent}%`}
      className={cx("h-1.5 w-full overflow-hidden rounded-full", trackClass)}
    >
      <div className={cx("h-full rounded-full", fillClass)} style={{ width: `${percent}%` }} />
    </div>
  );
}
