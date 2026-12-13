import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

const widths = {
  /** Reading and forms: the assistant, the account page. */
  narrow: "max-w-3xl",
  /** Tables and dashboards. */
  wide: "max-w-6xl",
};

/** One screen inside the app shell. Sets the browser tab title. */
export function Page({
  title,
  width = "narrow",
  className,
  children,
}: {
  /** Shown in the browser tab as "<title> · NEXORA". */
  title: string;
  width?: keyof typeof widths;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div
      className={cx("mx-auto w-full px-5 py-8 sm:px-8 lg:px-10 lg:py-10", widths[width], className)}
    >
      <title>{`${title} · NEXORA`}</title>
      {children}
    </div>
  );
}

export function PageHeader({
  title,
  eyebrow,
  description,
  actions,
  className,
}: {
  title: ReactNode;
  /** A short line above the title: where this is, or for whom. */
  eyebrow?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cx("flex flex-wrap items-end justify-between gap-x-6 gap-y-4", className)}>
      <div className="flex min-w-0 flex-col gap-2">
        {eyebrow && <p className="text-label font-medium text-ink-3">{eyebrow}</p>}
        <h1 className="text-heading font-semibold text-ink">{title}</h1>
        {description && <p className="max-w-2xl text-body text-ink-2">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </header>
  );
}
