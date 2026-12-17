/**
 * Usage: chat turns, answer times and ratings over whole local days.
 *
 * The server counts every event in the range (GET /admin/usage/summary)
 * and returns the totals and one row per day; this groups the days into
 * the chart's buckets (days, or weeks for 90 days) and names agents and
 * roles for the screen.
 */

import { z } from "zod";

import { roleLabel } from "@/features/auth/permissions";
import { AGENTS, type AgentId } from "@/lib/agents";
import type { Schema } from "@/lib/api/client";

import type { AuditEvent } from "./audit";
import { addDays, dayKey, formatDay, formatWeekday, parseDay, startOfWeek } from "./days";

export type UsageSummary = Schema<"UsageSummary">;

export const RANGES = {
  "7d": { label: "Last 7 days", days: 7, bucket: "day" },
  "30d": { label: "Last 30 days", days: 30, bucket: "day" },
  "90d": { label: "Last 90 days", days: 90, bucket: "week" },
} as const;

export type RangeKey = keyof typeof RANGES;
export const DEFAULT_RANGE: RangeKey = "7d";

export const usageSearch = z.object({
  range: z
    .enum(Object.keys(RANGES) as [RangeKey, ...RangeKey[]])
    .optional()
    .catch(undefined),
});

/** The first moment of a range: local midnight, `days - 1` days before
 * today, so "Last 7 days" is today and the six whole days before it. */
export function rangeStart(range: RangeKey, now: Date): Date {
  return addDays(now, -(RANGES[range].days - 1));
}

export interface Period {
  /** The bucket's first day, "2026-12-08". */
  key: string;
  start: Date;
  /** "Dec 8", or "Week of Dec 8". */
  label: string;
  /** "Mon, Dec 8", or "Dec 8 to Dec 14" (a one-day week: "Mon, Dec 14"). */
  longLabel: string;
  turns: number;
  answered: number;
  /** Failed with an error, or refused because an agent was outside the
   * user's role. */
  problems: number;
  agentRuns: Record<AgentId, number>;
}

export interface AgentUsage {
  id: AgentId;
  label: string;
  /** Turns that asked this agent, alone or with others. */
  runs: number;
  /** Of those, how many this agent failed in. */
  failedRuns: number;
  /** Answer times of the turns this agent answered alone. */
  time: Durations | null;
}

export interface Durations {
  count: number;
  medianMs: number;
  p90Ms: number;
  slowestMs: number;
}

export interface Usage {
  start: Date;
  /** The last day counted: today. */
  end: Date;
  bucket: "day" | "week";
  periods: Period[];
  turns: number;
  answered: number;
  failed: number;
  refused: number;
  /** Every turn's answer time. */
  time: Durations | null;
  /** The slowest turn, for its link to the audit log. */
  slowest: AuditEvent | null;
  agents: AgentUsage[];
  /** Turns that asked two or more agents, timed as a whole. */
  multiAgent: { turns: number; time: Durations | null };
  /** Turns that ran no agent: clarifying questions, refusals. */
  noAgent: number;
  roles: { role: string; label: string; turns: number }[];
  helpful: number;
  notHelpful: number;
  denials: number;
  injections: number;
}

function durations(time: UsageSummary["time"]): Durations | null {
  return time
    ? {
        count: time.count,
        medianMs: time.median_ms,
        p90Ms: time.p90_ms,
        slowestMs: time.slowest_ms,
      }
    : null;
}

function noRuns(): Record<AgentId, number> {
  return Object.fromEntries(AGENTS.map((agent) => [agent.id, 0])) as Record<AgentId, number>;
}

function periodsFor(range: RangeKey, start: Date, end: Date): Period[] {
  const bucket = RANGES[range].bucket;
  const periods: Period[] = [];
  let first = bucket === "week" ? startOfWeek(start) : start;
  while (first <= end) {
    const next = addDays(first, bucket === "week" ? 7 : 1);
    // The days this bucket counts: a week may start before the range
    // or end after today.
    const from = first < start ? start : first;
    const to = addDays(next, -1) > end ? end : addDays(next, -1);
    periods.push({
      key: dayKey(first),
      start: first,
      label: bucket === "week" ? `Week of ${formatDay(first)}` : formatDay(first),
      longLabel:
        bucket === "day"
          ? formatWeekday(first)
          : from.getTime() === to.getTime()
            ? formatWeekday(from)
            : `${formatDay(from)} to ${formatDay(to)}`,
      turns: 0,
      answered: 0,
      problems: 0,
      agentRuns: noRuns(),
    });
    first = next;
  }
  return periods;
}

/** The server's summary, grouped into the range's buckets. `now` is
 * the day the range ends on, today when it was asked for. */
export function summarizeUsage(range: RangeKey, summary: UsageSummary, now: Date): Usage {
  const start = rangeStart(range, now);
  const end = addDays(now, 0);
  const periods = periodsFor(range, start, end);
  // The bucket each day falls in: the last period starting on or before it.
  const periodOf = (at: Date) => periods.findLast((period) => period.start <= at);

  for (const day of summary.days) {
    const date = parseDay(day.day);
    const period = date && periodOf(date);
    if (!period) continue;
    period.turns += day.turns;
    period.answered += day.answered;
    period.problems += day.problems;
    for (const agent of AGENTS) period.agentRuns[agent.id] += day.agent_runs[agent.id] ?? 0;
  }

  const agents = new Map(summary.agents.map((agent) => [agent.agent, agent]));
  return {
    start,
    end,
    bucket: RANGES[range].bucket,
    periods,
    turns: summary.turns,
    answered: summary.answered,
    failed: summary.failed,
    refused: summary.refused,
    time: durations(summary.time),
    slowest: summary.slowest,
    agents: AGENTS.map((agent) => ({
      id: agent.id,
      label: agent.label,
      runs: agents.get(agent.id)?.runs ?? 0,
      failedRuns: agents.get(agent.id)?.failed_runs ?? 0,
      time: durations(agents.get(agent.id)?.time ?? null),
    })),
    multiAgent: {
      turns: summary.multi_agent.turns,
      time: durations(summary.multi_agent.time),
    },
    noAgent: summary.no_agent,
    roles: summary.roles
      .map(({ role, turns }) => ({
        role: role ?? "",
        label: role ? roleLabel(role) : "No role",
        turns,
      }))
      .sort((a, b) => b.turns - a.turns || a.label.localeCompare(b.label)),
    helpful: summary.helpful,
    notHelpful: summary.not_helpful,
    denials: summary.denials,
    injections: summary.injections,
  };
}

// A no-break space: "2 min 28 s" never wraps between number and unit.
const NBSP = "\u00a0";

/** "850 ms", "4.2 s", "24 s", "1 min 05 s". Each unit is picked after
 * rounding, so 59.6 s reads "1 min 00 s", never "60 s". */
export function formatDuration(ms: number): string {
  if (Math.round(ms) < 1000) return `${Math.round(ms)}${NBSP}ms`;
  const tenths = Math.round(ms / 100);
  if (tenths < 100) return `${(tenths / 10).toFixed(1)}${NBSP}s`;
  const whole = Math.round(ms / 1000);
  if (whole < 60) return `${whole}${NBSP}s`;
  return `${Math.floor(whole / 60)}${NBSP}min ${String(whole % 60).padStart(2, "0")}${NBSP}s`;
}

/** "67%"; "<1%" and ">99%" rather than rounding to 0% or 100%. */
export function formatShare(part: number, whole: number): string {
  if (whole === 0) return "0%";
  const share = (part / whole) * 100;
  if (share > 0 && share < 1) return "<1%";
  if (share > 99 && share < 100) return ">99%";
  return `${Math.round(share)}%`;
}
