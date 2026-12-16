import { BarChart3, Table2 } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { cx } from "@/lib/cx";

import { Button } from "../Button";

export interface LegendItem {
  label: string;
  /** A background utility for the swatch, e.g. "bg-agent-sales". */
  swatchClass: string;
}

/**
 * One chart: its title, the finding it shows, a legend when it has two
 * or more series, and its table twin. Every chart has a table view, so
 * no value is reachable only by hovering, and none by colour alone.
 */
export function ChartCard({
  title,
  finding,
  legend,
  chart,
  table,
  dimmed = false,
  className,
  headingLevel = 2,
}: {
  title: string;
  /** 3 when the card sits under a section heading of its own. */
  headingLevel?: 2 | 3;
  /** One line under the title: what the chart shows, in words. */
  finding?: ReactNode;
  legend?: LegendItem[];
  chart: ReactNode;
  /** The same values as a table. */
  table: ReactNode;
  /** While newer figures load, the old ones stay, faded. */
  dimmed?: boolean;
  className?: string;
}) {
  const [asTable, setAsTable] = useState(false);
  const titleId = useId();
  const Heading = headingLevel === 3 ? "h3" : "h2";

  return (
    <section
      aria-labelledby={titleId}
      className={cx(
        "flex min-w-0 flex-col rounded-lg border border-rule bg-surface p-5",
        className,
      )}
    >
      <header className="flex items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <Heading id={titleId} className="text-lead font-semibold text-ink">
            {title}
          </Heading>
          {finding && <p className="text-ui text-ink-2">{finding}</p>}
        </div>
        <Button
          variant="ghost"
          size="sm"
          // Names the chart: a page has several of these buttons.
          aria-label={`${asTable ? "Show chart" : "Show table"}: ${title}`}
          onClick={() => setAsTable((value) => !value)}
          className="shrink-0"
          icon={
            asTable ? (
              <BarChart3 aria-hidden className="size-4" />
            ) : (
              <Table2 aria-hidden className="size-4" />
            )
          }
        >
          {asTable ? "Show chart" : "Show table"}
        </Button>
      </header>

      {legend && legend.length > 1 && !asTable && (
        <ul aria-label="Legend" className="mt-3 flex flex-wrap gap-x-4 gap-y-1">
          {legend.map((item) => (
            <li key={item.label} className="flex items-center gap-1.5 text-label text-ink-2">
              <span aria-hidden className={cx("size-2.5 rounded-[2px]", item.swatchClass)} />
              {item.label}
            </li>
          ))}
        </ul>
      )}

      <div
        className={cx(
          "mt-4 min-w-0 transition-opacity duration-150",
          dimmed && "pointer-events-none opacity-50",
        )}
      >
        {asTable ? table : chart}
      </div>
    </section>
  );
}

/** The hover and focus readout: values lead, names follow. Visual
 * only: the chart announces the same values in words. */
export function ChartTooltip({
  title,
  rows,
  footer,
}: {
  title: string;
  rows: { label: string; value: string; keyClass?: string }[];
  footer?: ReactNode;
}) {
  return (
    <div className="flex min-w-44 flex-col gap-1.5 text-label">
      <p className="font-medium text-ink">{title}</p>
      {rows.map((row) => (
        <p key={row.label} className="flex items-center gap-2">
          {row.keyClass && (
            <span aria-hidden className={cx("h-0.5 w-3 shrink-0 rounded-full", row.keyClass)} />
          )}
          <span className="font-semibold tabular-nums text-ink">{row.value}</span>
          <span className="text-ink-2">{row.label}</span>
        </p>
      ))}
      {footer && <div className="border-t border-rule pt-1.5 text-ink-2">{footer}</div>}
    </div>
  );
}
