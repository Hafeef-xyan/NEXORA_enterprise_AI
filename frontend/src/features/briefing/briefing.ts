/**
 * The daily briefing in words. The figures come from the server (GET
 * /insights/briefing: only the person's areas and branches); the
 * sentences are fixed here. No model writes any of it.
 */
import { queryOptions } from "@tanstack/react-query";

import { count, inrShort, longMonth } from "@/features/insights/insights";
import { api, unwrap, type Schema } from "@/lib/api/client";

export type Briefing = Schema<"Briefing">;
export type Figure = Schema<"BriefingFigure">;

export const briefingQuery = queryOptions({
  queryKey: ["insights", "briefing"],
  queryFn: ({ signal }) => unwrap(api.GET("/api/v1/insights/briefing", { signal })),
  staleTime: 5 * 60_000,
});

/** "August 2018" for a whole month, else "1 to 14 August 2018". */
export function periodLabel(start: string, end: string): string {
  const [year, month, day] = end.split("-").map(Number);
  const lastDay = new Date(Date.UTC(year!, month!, 0)).getUTCDate();
  const name = longMonth(start.slice(0, 7));
  if (day === lastDay) return name;
  return day === 1 ? `1 ${name}` : `1 to ${day} ${name}`;
}

function show(figure: Figure, value: number): string {
  if (figure.unit === "inr") return inrShort(value);
  return figure.unit === "percent" ? `${value}%` : count(value);
}

/** Below this, a percentage makes one order more sound like news. */
const FEW = 20;

/** ", 23% more than in July 2018 (₹1.62 Cr)". Says which way it went,
 * never whether that is good. */
function compared(figure: Figure, before: string): string {
  const { value, previous, unit } = figure;
  if (previous === null || previous === undefined) return "";
  const then = show(figure, previous);
  if (then === show(figure, value)) return `, the same as in ${before}`;
  if (unit === "percent" || previous < FEW) return `, compared with ${then} in ${before}`;
  const change = Math.round((100 * (value - previous)) / previous);
  if (change === 0) return `, about the same as in ${before} (${then})`;
  return `, ${Math.abs(change)}% ${change > 0 ? "more" : "less"} than in ${before} (${then})`;
}

/** A sentence: words, the figure, more words. */
export type Sentence = readonly [before: string, figure: string, after: string];

export function sentence(figure: Figure, before: string): Sentence {
  const { key, value } = figure;
  const name = figure.name ?? "";
  const shown = show(figure, value);
  const change = compared(figure, before);
  const one = value === 1;
  switch (key) {
    case "revenue":
      return ["Revenue was ", shown, `${change}.`];
    case "orders":
      return ["", shown, `${one ? " order was" : " orders were"} shipped or completed${change}.`];
    case "top_branch":
      return [`${name} brought in the most: `, shown, "."];
    case "top_product":
      return [`${name} sold the most units: `, shown, "."];
    case "invoiced":
      return ["Invoices came to ", shown, `${change}.`];
    case "unpaid":
      return ["Of that, ", shown, " is still unpaid."];
    case "purchases":
      return ["Purchase orders came to ", shown, `${change}.`];
    case "production":
      return ["", shown, `${one ? " production order" : " production orders"} started${change}.`];
    case "stock_units":
      return ["", shown, `${one ? " unit is" : " units are"} in stock now.`];
    case "stock_value":
      return ["At cost, that stock is worth ", shown, "."];
    case "employees":
      return ["", shown, `${one ? " person works" : " people work"} here now.`];
    case "late":
      return ["", shown, ` of check-ins were late${change}.`];
  }
}
