// Only the generated API types: the smoke tests' fake API uses this
// file too, outside the app's "@/" paths.
import type { components } from "../lib/api/schema";

type AuditEvent = components["schemas"]["AuditEvent"];
type FeedbackEntry = components["schemas"]["FeedbackEntry"];
type UsageSummary = components["schemas"]["UsageSummary"];

/** "2026-12-08" for a time's local day. */
const dayKey = (date: Date) =>
  [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map((part) => String(part).padStart(2, "0"))
    .join("-");

/** Local midnight at the start of a "2026-12-08" day, `plus` days on. */
function localDay(key: string, plus = 0): Date {
  const [year, month, day] = key.split("-").map(Number);
  return new Date(year!, month! - 1, day! + plus);
}

const AGENTS = ["sales", "finance", "operations", "inventory", "hr", "knowledge"];

function nearestRank(values: number[]) {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const at = (share: number) =>
    sorted[Math.min(sorted.length, Math.max(1, Math.ceil(share * sorted.length))) - 1]!;
  return { count: sorted.length, median_ms: at(0.5), p90_ms: at(0.9), slowest_ms: sorted.at(-1)! };
}

/**
 * What GET /admin/usage/summary returns for these events, counted the
 * server's way over the test's local days (the server is tested on its
 * own; this only lets screen tests start from audit events).
 */
export function usageSummary(
  events: AuditEvent[],
  feedback: FeedbackEntry[],
  startDate: string,
  endDate: string,
): UsageSummary {
  const since = localDay(startDate);
  const until = localDay(endDate, 1);
  const within = (at: string) => new Date(at) >= since && new Date(at) < until;
  const chat = events.filter((event) => event.action === "chat" && within(event.created_at));
  const turns = chat.map((event) => {
    const detail = event.detail as Record<string, unknown>;
    const listed = Array.isArray(detail.agents) ? (detail.agents as string[]) : [];
    const status = (detail.agent_status ?? {}) as Record<string, string>;
    const duration = typeof detail.duration_ms === "number" ? detail.duration_ms : null;
    return {
      event,
      day: dayKey(new Date(event.created_at)),
      agents: AGENTS.filter((agent) => listed.includes(agent)),
      failed: (agent: string) => status[agent] === "failed",
      duration,
      problem: event.status === "failure" || event.status === "denied",
    };
  });
  const timed = (list: typeof turns) =>
    nearestRank(list.flatMap((turn) => (turn.duration === null ? [] : [turn.duration])));

  const days = new Map<string, UsageSummary["days"][number]>();
  for (const turn of turns) {
    const day = days.get(turn.day) ?? {
      day: turn.day,
      turns: 0,
      answered: 0,
      problems: 0,
      agent_runs: {},
    };
    day.turns += 1;
    if (turn.problem) day.problems += 1;
    else day.answered += 1;
    for (const agent of turn.agents) day.agent_runs[agent] = (day.agent_runs[agent] ?? 0) + 1;
    days.set(turn.day, day);
  }

  const roles = new Map<string | null, number>();
  for (const turn of turns) roles.set(turn.event.role, (roles.get(turn.event.role) ?? 0) + 1);
  const slowest = turns
    .filter((turn) => turn.duration !== null)
    .sort((a, b) => b.duration! - a.duration! || b.event.id - a.event.id)[0];
  const ratings = feedback.filter((entry) => within(entry.updated_at));
  const multi = turns.filter((turn) => turn.agents.length > 1);

  return {
    start_date: startDate,
    end_date: endDate,
    time_zone: "UTC",
    turns: turns.length,
    answered: turns.filter((turn) => !turn.problem).length,
    failed: turns.filter((turn) => turn.event.status === "failure").length,
    refused: turns.filter((turn) => turn.event.status === "denied").length,
    no_agent: turns.filter((turn) => turn.agents.length === 0).length,
    time: timed(turns),
    slowest: slowest?.event ?? null,
    days: [...days.values()].sort((a, b) => a.day.localeCompare(b.day)),
    agents: AGENTS.map((agent) => ({
      agent,
      runs: turns.filter((turn) => turn.agents.includes(agent)).length,
      failed_runs: turns.filter((turn) => turn.agents.includes(agent) && turn.failed(agent)).length,
      time: timed(turns.filter((turn) => turn.agents.length === 1 && turn.agents[0] === agent)),
    })),
    multi_agent: { turns: multi.length, time: timed(multi) },
    roles: [...roles].map(([role, count]) => ({ role, turns: count })),
    helpful: ratings.filter((entry) => entry.rating === "up").length,
    not_helpful: ratings.filter((entry) => entry.rating === "down").length,
    denials: events.filter((e) => e.action === "access_denied" && within(e.created_at)).length,
    injections: events.filter(
      (e) => e.action === "prompt_injection_suspected" && within(e.created_at),
    ).length,
  };
}
