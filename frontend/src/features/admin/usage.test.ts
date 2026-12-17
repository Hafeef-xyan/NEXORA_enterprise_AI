import { auditEvent } from "@/test/fake-admin";

import { auditQuery, auditSearch, filtersOf, sinceLabel } from "./audit";
import { addDays, dayKey, parseDay, startOfWeek } from "./days";
import {
  formatDuration,
  formatShare,
  rangeStart,
  summarizeUsage,
  type UsageSummary,
} from "./usage";

// Monday, Dec 14, 2026, mid-afternoon.
const NOW = new Date(2026, 11, 14, 15, 0);

const time = (median: number, p90 = median, slowest = p90, count = 1) => ({
  count,
  median_ms: median,
  p90_ms: p90,
  slowest_ms: slowest,
});

const SLOWEST = auditEvent(4, "chat", { detail: { duration_ms: 90_000 } });

/** What the server returns for Dec 8 to Dec 14: the counting itself is
 * the server's, tested there. */
function summary(overrides: Partial<UsageSummary> = {}): UsageSummary {
  return {
    start_date: "2026-12-08",
    end_date: "2026-12-14",
    time_zone: "Asia/Kolkata",
    turns: 5,
    answered: 3,
    failed: 1,
    refused: 1,
    no_agent: 1,
    time: time(40_000, 90_000, 90_000, 4),
    slowest: SLOWEST,
    days: [
      { day: "2026-12-08", turns: 2, answered: 2, problems: 0, agent_runs: { sales: 2 } },
      {
        day: "2026-12-10",
        turns: 1,
        answered: 0,
        problems: 1,
        agent_runs: { sales: 1, finance: 1 },
      },
      { day: "2026-12-12", turns: 1, answered: 0, problems: 1, agent_runs: {} },
      { day: "2026-12-14", turns: 1, answered: 1, problems: 0, agent_runs: { knowledge: 1 } },
    ],
    agents: [
      { agent: "sales", runs: 3, failed_runs: 0, time: time(20_000, 40_000, 40_000, 2) },
      { agent: "finance", runs: 1, failed_runs: 1, time: null },
      { agent: "knowledge", runs: 1, failed_runs: 0, time: time(60_000) },
    ],
    multi_agent: { turns: 1, time: time(90_000) },
    roles: [
      { role: "fin", turns: 1 },
      { role: "sales", turns: 3 },
      { role: null, turns: 1 },
    ],
    helpful: 2,
    not_helpful: 1,
    denials: 2,
    injections: 0,
    ...overrides,
  };
}

describe("usage ranges", () => {
  it("starts a range at local midnight, counting today as a whole day", () => {
    expect(rangeStart("7d", NOW)).toEqual(new Date(2026, 11, 8));
    expect(rangeStart("30d", NOW)).toEqual(new Date(2026, 10, 15));
    expect(rangeStart("90d", NOW)).toEqual(new Date(2026, 8, 16));
  });

  it("buckets by day, one column for each day of the range", () => {
    const usage = summarizeUsage("7d", summary(), NOW);
    expect(usage.periods.map((period) => period.key)).toEqual([
      "2026-12-08",
      "2026-12-09",
      "2026-12-10",
      "2026-12-11",
      "2026-12-12",
      "2026-12-13",
      "2026-12-14",
    ]);
    expect(usage.periods[0]).toMatchObject({ label: "Dec 8", longLabel: "Tue, Dec 8" });
  });

  it("buckets 90 days by week, labelling each week by the days it counts", () => {
    const days = [
      { day: "2026-09-16", turns: 1, answered: 1, problems: 0, agent_runs: { sales: 1 } },
      { day: "2026-09-17", turns: 2, answered: 1, problems: 1, agent_runs: { sales: 2 } },
    ];
    const usage = summarizeUsage("90d", summary({ days }), NOW);

    expect(usage.bucket).toBe("week");
    expect(usage.periods).toHaveLength(14);
    // The first week starts on Monday, Sep 14, before the range does.
    expect(usage.periods[0]).toMatchObject({
      key: "2026-09-14",
      label: "Week of Sep 14",
      longLabel: "Sep 16 to Sep 20",
      turns: 3,
      answered: 2,
      problems: 1,
    });
    expect(usage.periods[0]!.agentRuns.sales).toBe(3);
    expect(usage.periods.at(-2)!.longLabel).toBe("Dec 7 to Dec 13");
    // The current week has only today in it.
    expect(usage.periods.at(-1)!.longLabel).toBe("Mon, Dec 14");
  });
});

describe("usage figures", () => {
  const usage = summarizeUsage("7d", summary(), NOW);

  it("places each day's turns in its column", () => {
    expect(usage).toMatchObject({ turns: 5, answered: 3, failed: 1, refused: 1, noAgent: 1 });
    expect(usage.periods.map((period) => [period.answered, period.problems])).toEqual([
      [2, 0],
      [0, 0],
      [0, 1],
      [0, 0],
      [0, 1],
      [0, 0],
      [1, 0],
    ]);
    expect(usage.periods[2]!.agentRuns).toMatchObject({ sales: 1, finance: 1, knowledge: 0 });
  });

  it("lists every agent in the app's order, with zeros for any the server left out", () => {
    const byId = Object.fromEntries(usage.agents.map((agent) => [agent.id, agent]));
    expect(usage.agents.map((agent) => agent.id)).toEqual([
      "sales",
      "finance",
      "operations",
      "inventory",
      "hr",
      "knowledge",
    ]);
    expect(byId.sales).toMatchObject({
      label: "Sales",
      runs: 3,
      failedRuns: 0,
      time: { count: 2, medianMs: 20_000, p90Ms: 40_000, slowestMs: 40_000 },
    });
    expect(byId.finance).toMatchObject({ runs: 1, failedRuns: 1, time: null });
    expect(byId.hr).toMatchObject({ runs: 0, failedRuns: 0, time: null });
    expect(usage.multiAgent).toEqual({
      turns: 1,
      time: { count: 1, medianMs: 90_000, p90Ms: 90_000, slowestMs: 90_000 },
    });
  });

  it("keeps every turn's times and the slowest turn for its link", () => {
    expect(usage.time).toEqual({ count: 4, medianMs: 40_000, p90Ms: 90_000, slowestMs: 90_000 });
    expect(usage.slowest).toBe(SLOWEST);
  });

  it("ranks the roles that asked, naming a missing role", () => {
    expect(usage.roles).toEqual([
      { role: "sales", label: "Sales", turns: 3 },
      { role: "fin", label: "Finance", turns: 1 },
      { role: "", label: "No role", turns: 1 },
    ]);
  });

  it("passes on ratings, denials and injections", () => {
    expect(usage).toMatchObject({ helpful: 2, notHelpful: 1, denials: 2, injections: 0 });
  });

  it("copes with a range that has nothing in it", () => {
    const empty = summarizeUsage(
      "7d",
      summary({
        turns: 0,
        answered: 0,
        failed: 0,
        refused: 0,
        no_agent: 0,
        time: null,
        slowest: null,
        days: [],
        agents: [],
        multi_agent: { turns: 0, time: null },
        roles: [],
      }),
      NOW,
    );
    expect(empty).toMatchObject({ turns: 0, time: null, slowest: null, roles: [] });
    expect(empty.periods).toHaveLength(7);
    expect(empty.periods.every((period) => period.turns === 0)).toBe(true);
  });
});

describe("usage formatting", () => {
  it("writes durations in the unit that fits, after rounding", () => {
    const plain = (ms: number) => formatDuration(ms).replaceAll("\u00a0", " ");
    expect(plain(850)).toBe("850 ms");
    expect(plain(999.6)).toBe("1.0 s");
    expect(plain(4_240)).toBe("4.2 s");
    expect(plain(9_960)).toBe("10 s");
    expect(plain(24_400)).toBe("24 s");
    expect(plain(59_600)).toBe("1 min 00 s");
    expect(plain(65_000)).toBe("1 min 05 s");
    // Never wraps between a number and its unit.
    expect(formatDuration(65_000)).toBe("1\u00a0min 05\u00a0s");
  });

  it("never rounds a share to none or all", () => {
    expect(formatShare(1, 3)).toBe("33%");
    expect(formatShare(1, 200)).toBe("<1%");
    expect(formatShare(199, 200)).toBe(">99%");
    expect(formatShare(2, 2)).toBe("100%");
    expect(formatShare(0, 0)).toBe("0%");
  });
});

describe("days", () => {
  it("reads and writes local days, rejecting ones that don't exist", () => {
    expect(dayKey(new Date(2026, 0, 5, 23, 59))).toBe("2026-01-05");
    expect(parseDay("2026-12-08")).toEqual(new Date(2026, 11, 8));
    expect(parseDay("2026-02-30")).toBeNull();
    expect(parseDay("2026-2-3")).toBeNull();
    expect(addDays(new Date(2026, 11, 31, 18), 1)).toEqual(new Date(2027, 0, 1));
  });

  it("starts weeks on Monday", () => {
    expect(startOfWeek(new Date(2026, 11, 13, 20))).toEqual(new Date(2026, 11, 7));
    expect(startOfWeek(new Date(2026, 11, 14, 8))).toEqual(new Date(2026, 11, 14));
  });
});

describe("audit log from a day", () => {
  it("accepts a real day as since, alongside the presets", () => {
    expect(auditSearch.parse({ since: "2026-12-08" }).since).toBe("2026-12-08");
    expect(auditSearch.parse({ since: "7d" }).since).toBe("7d");
    expect(auditSearch.parse({ since: "2026-13-01" }).since).toBeUndefined();
  });

  it("asks the API from that day's local midnight and says so", () => {
    const query = auditQuery(filtersOf(auditSearch.parse({ since: "2026-12-08" })), NOW.getTime());
    expect(query.since).toBe(new Date(2026, 11, 8).toISOString());
    expect(sinceLabel("2026-12-08")).toBe("Since Tue, Dec 8");
    expect(sinceLabel("7d")).toBe("Last 7 days");
  });
});
