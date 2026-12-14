/**
 * Usage, worked out in the browser from the audit log and the ratings.
 *
 * There is no usage endpoint: the figures are counted here from chat
 * events (one per turn), access denials, suspected prompt injections
 * and ratings, over whole local days. The screen states the range and
 * says when the read stopped short of it.
 */

import { z } from "zod";

import { roleLabel } from "@/features/auth/permissions";
import { AGENTS, type AgentId } from "@/lib/agents";

import type { AuditEvent } from "./audit";
import { addDays, dayKey, formatDay, formatWeekday, startOfWeek } from "./days";
import type { FeedbackEntry } from "./queries";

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

/** At most this many events of one kind are read for a range (the
 * API gives 500 a page); past it, the screen says the count is partial. */
export const MAX_EVENTS = 2000;

/** The first moment of a range: local midnight, `days - 1` days before
 * today, so "Last 7 days" is today and the six whole days before it. */
export function rangeStart(range: RangeKey, now: Date): Date {
  return addDays(now, -(RANGES[range].days - 1));
}

export interface UsageSource {
  chat: AuditEvent[];
  denials: AuditEvent[];
  injections: AuditEvent[];
  ratings: FeedbackEntry[];
  /** Kinds of event whose read stopped at MAX_EVENTS. */
  partial: ("chat" | "denials" | "injections" | "ratings")[];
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
  partial: UsageSource["partial"];
}

/** The value below which `share` of the sorted values fall (nearest rank). */
function percentile(sorted: number[], share: number): number {
  const rank = Math.ceil(share * sorted.length);
  return sorted[Math.min(sorted.length, Math.max(1, rank)) - 1]!;
}

export function summarizeDurations(values: number[]): Durations | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return {
    count: sorted.length,
    medianMs: percentile(sorted, 0.5),
    p90Ms: percentile(sorted, 0.9),
    slowestMs: sorted.at(-1)!,
  };
}

interface Turn {
  event: AuditEvent;
  at: Date;
  agents: AgentId[];
  failedAgents: Set<string>;
  durationMs: number | null;
}

function turnOf(event: AuditEvent): Turn {
  const detail = (event.detail ?? {}) as Record<string, unknown>;
  const agents = Array.isArray(detail.agents)
    ? AGENTS.map((agent) => agent.id).filter((id) => (detail.agents as unknown[]).includes(id))
    : [];
  const status =
    detail.agent_status && typeof detail.agent_status === "object"
      ? (detail.agent_status as Record<string, unknown>)
      : {};
  const duration = detail.duration_ms;
  return {
    event,
    at: new Date(event.created_at),
    agents,
    failedAgents: new Set(Object.keys(status).filter((id) => status[id] === "failed")),
    durationMs: typeof duration === "number" && Number.isFinite(duration) ? duration : null,
  };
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

export function summarizeUsage(range: RangeKey, source: UsageSource, now: Date): Usage {
  const start = rangeStart(range, now);
  const end = addDays(now, 0);
  const periods = periodsFor(range, start, end);
  // The bucket each turn falls in: the last period starting on or before it.
  const periodOf = (at: Date) => periods.findLast((period) => period.start <= at);

  const turns = source.chat.map(turnOf).filter((turn) => turn.at >= start);
  let answered = 0;
  let failed = 0;
  let refused = 0;
  let noAgent = 0;
  const roles = new Map<string, number>();
  const soloTimes = new Map<AgentId, number[]>();
  const multiTimes: number[] = [];
  let multiTurns = 0;
  const agentRuns = noRuns();
  const agentFailures = noRuns();

  for (const turn of turns) {
    const period = periodOf(turn.at);
    const status = turn.event.status;
    if (status === "failure") failed += 1;
    else if (status === "denied") refused += 1;
    else answered += 1;

    if (period) {
      period.turns += 1;
      if (status === "failure" || status === "denied") period.problems += 1;
      else period.answered += 1;
    }

    const role = turn.event.role ?? "";
    roles.set(role, (roles.get(role) ?? 0) + 1);

    if (turn.agents.length === 0) noAgent += 1;
    if (turn.agents.length > 1) {
      multiTurns += 1;
      if (turn.durationMs !== null) multiTimes.push(turn.durationMs);
    }
    for (const id of turn.agents) {
      agentRuns[id] += 1;
      if (period) period.agentRuns[id] += 1;
      if (turn.failedAgents.has(id)) agentFailures[id] += 1;
    }
    const [only] = turn.agents;
    if (turn.agents.length === 1 && only && turn.durationMs !== null) {
      soloTimes.set(only, [...(soloTimes.get(only) ?? []), turn.durationMs]);
    }
  }

  const timed = turns.filter((turn) => turn.durationMs !== null);
  const slowest = timed.reduce<Turn | null>(
    (worst, turn) => (worst === null || turn.durationMs! > worst.durationMs! ? turn : worst),
    null,
  );
  const inRange = (at: string) => new Date(at) >= start;
  const ratings = source.ratings.filter((entry) => inRange(entry.updated_at));

  return {
    start,
    end,
    bucket: RANGES[range].bucket,
    periods,
    turns: turns.length,
    answered,
    failed,
    refused,
    time: summarizeDurations(timed.map((turn) => turn.durationMs!)),
    slowest: slowest?.event ?? null,
    agents: AGENTS.map((agent) => ({
      id: agent.id,
      label: agent.label,
      runs: agentRuns[agent.id],
      failedRuns: agentFailures[agent.id],
      time: summarizeDurations(soloTimes.get(agent.id) ?? []),
    })),
    multiAgent: { turns: multiTurns, time: summarizeDurations(multiTimes) },
    noAgent,
    roles: [...roles]
      .map(([role, count]) => ({ role, label: role ? roleLabel(role) : "No role", turns: count }))
      .sort((a, b) => b.turns - a.turns || a.label.localeCompare(b.label)),
    helpful: ratings.filter((entry) => entry.rating === "up").length,
    notHelpful: ratings.filter((entry) => entry.rating === "down").length,
    denials: source.denials.filter((event) => inRange(event.created_at)).length,
    injections: source.injections.filter((event) => inRange(event.created_at)).length,
    partial: source.partial,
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
