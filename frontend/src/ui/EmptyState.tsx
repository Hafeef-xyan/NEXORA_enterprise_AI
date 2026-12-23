import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

interface EmptyStateProps {
  icon?: ReactNode;
  /** A drawing at its own size, shown in place of the icon. */
  art?: ReactNode;
  title: string;
  description?: ReactNode;
  /** The next step: a button or link that fills the empty space. */
  action?: ReactNode;
  className?: string;
}

export function EmptyState({ icon, art, title, description, action, className }: EmptyStateProps) {
  return (
    <div
      className={cx(
        "flex flex-col items-center gap-2 px-6 py-12 text-center text-ink-2",
        "[&_svg:not(.dottie)]:size-6",
        className,
      )}
    >
      {art}
      {!art && icon && (
        <div className="mb-2 flex size-12 items-center justify-center rounded-lg bg-sunk text-ink-3">
          {icon}
        </div>
      )}
      <h3 className="text-title font-semibold text-ink">{title}</h3>
      {description && <p className="max-w-md text-ui">{description}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}
