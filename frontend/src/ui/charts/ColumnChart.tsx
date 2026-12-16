import { scaleBand, scaleLinear } from "@visx/scale";
import { BarRounded } from "@visx/shape";
import {
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";

import { cx } from "@/lib/cx";

export interface ColumnSeries {
  key: string;
  label: string;
  /** A fill utility, e.g. "fill-viz-neutral". */
  fillClass: string;
}

export interface Column {
  key: string;
  /** Under the column: "Dec 8". */
  label: string;
  /** One value per series, bottom of the stack first. */
  values: number[];
}

const PLOT_HEIGHT = 200;
const MARGIN = { top: 20, right: 4, bottom: 28, left: 36 };
/** Marks stay thin: never wider than this, whatever the space. */
const MAX_BAR = 24;
/** The surface-coloured gap between stacked segments. */
const GAP = 2;
const RADIUS = 4;
/** Room an x label needs, so labels thin out instead of colliding. */
const LABEL_ROOM = 52;

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    setWidth(element.clientWidth);
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/**
 * Stacked columns, one per period, on one baseline. Pointer or arrow
 * keys pick a column; its details show in a tooltip and are announced.
 */
export function ColumnChart({
  label,
  series,
  columns,
  tooltip,
  describe,
  formatValue = (value) => value.toLocaleString(),
}: {
  /** The chart's accessible name. */
  label: string;
  series: ColumnSeries[];
  columns: Column[];
  tooltip: (index: number) => ReactNode;
  /** The column's values in words, for screen readers. */
  describe: (index: number) => string;
  /** Axis and peak labels: "₹2 Cr" rather than 20,000,000. */
  formatValue?: (value: number) => string;
}) {
  const [ref, width] = useWidth();
  const [active, setActive] = useState<number | null>(null);

  const totals = columns.map((column) => column.values.reduce((sum, value) => sum + value, 0));
  const max = Math.max(1, ...totals);
  const y = scaleLinear({ domain: [0, max], range: [PLOT_HEIGHT, 0], nice: true });
  const ticks = y.ticks(4).filter((tick) => Number.isInteger(tick));
  // Room for the widest axis label (caption text is about 7px a character).
  const left = Math.max(
    MARGIN.left,
    8 + 7 * Math.max(0, ...ticks.map((tick) => formatValue(tick).length)),
  );

  const innerWidth = Math.max(0, width - left - MARGIN.right);
  const x = scaleBand({ domain: columns.map((column) => column.key), range: [0, innerWidth] });
  const step = x.step();
  const barWidth = Math.max(2, Math.min(MAX_BAR, step * 0.6));
  const labelEvery = Math.max(1, Math.ceil(LABEL_ROOM / Math.max(step, 1)));
  const peak = totals.indexOf(Math.max(...totals));

  function pick(event: PointerEvent<SVGRectElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const index = Math.floor((event.clientX - box.left) / Math.max(step, 1));
    setActive(Math.min(columns.length - 1, Math.max(0, index)));
  }

  function onKeyDown(event: KeyboardEvent) {
    const last = columns.length - 1;
    const moves: Record<string, number> = {
      ArrowLeft: Math.max(0, (active ?? last + 1) - 1),
      ArrowRight: Math.min(last, (active ?? -1) + 1),
      Home: 0,
      End: last,
    };
    if (event.key in moves) {
      event.preventDefault();
      setActive(moves[event.key]!);
    } else if (event.key === "Escape") {
      setActive(null);
    }
  }

  // The tooltip sits beside the column, inside the plot: to its right,
  // or to its left in the right half, so it never covers the column.
  const activeLeft = active === null ? 0 : left + (x(columns[active]!.key) ?? 0);
  const onRight = activeLeft + step / 2 < width / 2;

  return (
    <div ref={ref} className="relative">
      <div
        role="group"
        tabIndex={0}
        aria-label={`${label}. Use the arrow keys to read each column.`}
        onKeyDown={onKeyDown}
        onFocus={() => setActive((current) => current ?? columns.length - 1)}
        onBlur={() => setActive(null)}
        className="rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
      >
        {width > 0 && (
          <svg
            width={width}
            height={PLOT_HEIGHT + MARGIN.top + MARGIN.bottom}
            aria-hidden
            className="block overflow-visible"
          >
            <g transform={`translate(${left},${MARGIN.top})`}>
              {ticks.map((tick) => (
                <g key={tick} transform={`translate(0,${y(tick)})`}>
                  <line
                    x2={innerWidth}
                    className={tick === 0 ? "stroke-rule-strong" : "stroke-rule"}
                    strokeWidth={1}
                    shapeRendering="crispEdges"
                  />
                  <text
                    x={-8}
                    dy="0.32em"
                    textAnchor="end"
                    className="fill-ink-3 text-caption tabular-nums"
                  >
                    {formatValue(tick)}
                  </text>
                </g>
              ))}

              {active !== null && (
                <rect
                  x={x(columns[active]!.key)}
                  width={step}
                  height={PLOT_HEIGHT}
                  className="fill-sunk"
                />
              )}

              {columns.map((column, index) => {
                const left = (x(column.key) ?? 0) + (step - barWidth) / 2;
                const filled = column.values
                  .map((value, part) => ({ value, part }))
                  .filter((segment) => segment.value > 0);
                let base = 0;
                return (
                  <g key={column.key}>
                    {filled.map(({ value, part }, order) => {
                      const top = y(base + value);
                      const bottom = y(base) - (order > 0 ? GAP : 0);
                      base += value;
                      const height = Math.max(0, bottom - top);
                      if (height <= 0) return null;
                      const isTop = order === filled.length - 1;
                      return (
                        <BarRounded
                          key={series[part]!.key}
                          x={left}
                          y={top}
                          width={barWidth}
                          height={height}
                          radius={isTop ? Math.min(RADIUS, height / 2, barWidth / 2) : 0}
                          top={isTop}
                          className={series[part]!.fillClass}
                        />
                      );
                    })}
                    {index === peak && totals[index]! > 0 && (
                      <text
                        x={left + barWidth / 2}
                        y={y(totals[index]!) - 6}
                        textAnchor="middle"
                        className="fill-ink-2 text-caption font-medium tabular-nums"
                      >
                        {formatValue(totals[index]!)}
                      </text>
                    )}
                    {(columns.length - 1 - index) % labelEvery === 0 && (
                      <text
                        x={(x(column.key) ?? 0) + step / 2}
                        y={PLOT_HEIGHT + 18}
                        textAnchor="middle"
                        className="fill-ink-3 text-caption"
                      >
                        {column.label}
                      </text>
                    )}
                  </g>
                );
              })}

              <rect
                width={innerWidth}
                height={PLOT_HEIGHT}
                fill="transparent"
                onPointerMove={pick}
                onPointerDown={pick}
                onPointerLeave={() => setActive(null)}
              />
            </g>
          </svg>
        )}
      </div>

      {active !== null && (
        <div
          aria-hidden
          className={cx(
            "pointer-events-none absolute z-10 rounded-md bg-surface px-3 py-2 shadow-float",
            !onRight && "-translate-x-full",
          )}
          style={{ left: onRight ? activeLeft + step + 4 : activeLeft - 4, top: MARGIN.top }}
        >
          {tooltip(active)}
        </div>
      )}
      <p aria-live="polite" className="sr-only">
        {active === null ? "" : describe(active)}
      </p>
    </div>
  );
}
