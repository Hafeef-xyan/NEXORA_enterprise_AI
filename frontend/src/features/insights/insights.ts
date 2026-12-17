/**
 * Business dashboards: the period picked in the URL, the figures for it
 * (GET /insights/overview), and how money reads on screen.
 *
 * The API returns only the areas the user's role can read, limited to
 * their branches; this module never decides either.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { z } from "zod";

import { api, unwrap, type Schema } from "@/lib/api/client";

export type Insights = Schema<"InsightsOverview">;

export const QUARTERS = ["q1", "q2", "q3", "q4"] as const;
export type Quarter = (typeof QUARTERS)[number];
export type PeriodPart = "year" | Quarter;

/** The sample company data is most complete in 2017. */
export const DEFAULT_YEAR = 2017;

export const insightsSearch = z.object({
  year: z.coerce.number().int().min(2000).max(2100).optional().catch(undefined),
  part: z
    .enum(["year", ...QUARTERS])
    .optional()
    .catch(undefined),
});

export interface Period {
  year: number;
  part: PeriodPart;
  /** YYYY-MM-DD, as the API takes them. */
  start: string;
  end: string;
  label: string;
}

const pad = (n: number) => String(n).padStart(2, "0");
const lastDay = (year: number, month: number) => new Date(Date.UTC(year, month, 0)).getUTCDate();

export function periodOf(year: number, part: PeriodPart): Period {
  if (part === "year") {
    return { year, part, start: `${year}-01-01`, end: `${year}-12-31`, label: String(year) };
  }
  const quarter = QUARTERS.indexOf(part);
  const first = quarter * 3 + 1;
  const last = first + 2;
  return {
    year,
    part,
    start: `${year}-${pad(first)}-01`,
    end: `${year}-${pad(last)}-${pad(lastDay(year, last))}`,
    label: `Q${quarter + 1} ${year}`,
  };
}

/** The years with any sample data, for the year picker. */
export function yearsIn(span: Insights["data_span"] | undefined): number[] {
  const first = Number(span?.first?.slice(0, 4)) || DEFAULT_YEAR;
  const last = Number(span?.last?.slice(0, 4)) || DEFAULT_YEAR;
  const years = [];
  for (let year = Math.min(first, DEFAULT_YEAR); year <= Math.max(last, DEFAULT_YEAR); year++) {
    years.push(year);
  }
  return years;
}

/** Whether the period reaches outside the sample data, so some months
 * read as zero for that reason alone. */
export function outsideSpan(period: Period, span: Insights["data_span"]): boolean {
  if (!span.first || !span.last) return false;
  return period.start < span.first || period.end > span.last;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LONG_MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

/** "2017-03" → "Mar". */
export function monthLabel(month: string): string {
  return MONTHS[Number(month.slice(5, 7)) - 1] ?? month;
}

/** "2017-03" → "March 2017". */
export function longMonth(month: string): string {
  return `${LONG_MONTHS[Number(month.slice(5, 7)) - 1] ?? month} ${month.slice(0, 4)}`;
}

/** "2016-08-01" → "Aug 1, 2016". */
export function formatDate(iso: string): string {
  const [year, month, day] = iso.split("-").map(Number);
  return `${MONTHS[month! - 1]} ${day}, ${year}`;
}

/**
 * Money at a glance, in the Indian units people read it in (the unit
 * never wraps away from its number):
 * ₹9.51 Cr, ₹19.5 Cr, ₹4.06 L, ₹98,500: three significant figures, so
 * a tile never overflows. The exact amount goes beside it.
 */
export function inrShort(amount: number): string {
  const sign = amount < 0 ? "−" : "";
  const value = Math.abs(amount);
  if (value >= 1e7) return `${sign}₹${(value / 1e7).toFixed(value >= 1e8 ? 1 : 2)}\u00a0Cr`;
  if (value >= 1e5) return `${sign}₹${(value / 1e5).toFixed(value >= 1e6 ? 1 : 2)}\u00a0L`;
  return `${sign}₹${Math.round(value).toLocaleString("en-IN")}`;
}

/** Axis labels: as short as they can be, "₹2 Cr", "₹50 L". */
export function inrAxis(amount: number): string {
  if (amount === 0) return "0";
  const trim = (n: number) => String(Number(n.toFixed(1)));
  if (amount >= 1e7) return `₹${trim(amount / 1e7)} Cr`;
  if (amount >= 1e5) return `₹${trim(amount / 1e5)} L`;
  if (amount >= 1e3) return `₹${trim(amount / 1e3)}k`;
  return `₹${amount}`;
}

/** The exact amount, grouped as the assistant's answers write it, so a
 * figure here can be matched to one in a chat answer. */
export function inrExact(amount: number): string {
  return `₹${amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function count(value: number): string {
  return Math.round(value).toLocaleString("en-US");
}

/** "48%" with one decimal under 10%. */
export function share(part: number, whole: number): string {
  if (whole <= 0) return "—";
  const percent = (100 * part) / whole;
  return `${percent < 10 ? percent.toFixed(1) : Math.round(percent)}%`;
}

export function coverageText(covered: Insights["branches_covered"]): string {
  if (typeof covered === "string") return covered;
  if (covered.length === 0) return "no branches";
  if (covered.length === 1) return covered[0]!;
  return `${covered.slice(0, -1).join(", ")} and ${covered.at(-1)}`;
}

export const insightsKeys = {
  overview: (period: Period) => ["insights", period.start, period.end] as const,
};

export function useInsights(period: Period) {
  return useQuery({
    queryKey: insightsKeys.overview(period),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/insights/overview", {
          params: { query: { start_date: period.start, end_date: period.end } },
          signal,
        }),
      ),
    // The figures of the last period stay, faded, until these arrive.
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  });
}
