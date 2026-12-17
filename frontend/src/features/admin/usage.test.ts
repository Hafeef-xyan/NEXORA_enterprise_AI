import { auditEvent, feedbackEntry } from "@/test/fake-admin";

import { auditQuery, auditSearch, filtersOf, sinceLabel } from "./audit";
import { addDays, dayKey, parseDay, startOfWeek } from "./days";
import {
  formatDuration,
  formatShare,
  rangeStart,
  summarizeDurations,
  summarizeUsage,
  type UsageSource,
} from "./usage";

/** Local time, so the tests mean the same days in every time zone. */
const local = (month: number, day: number, hour = 9) =>
  new Date(2026, month - 1, day, hour).toISOString();

// Monday, Dec 14, 2026, mid-afternoon.
const NOW = new Date(2026, 11, 14, 15, 0);

function turn(
  id: number,
  at: string,
  {
    status = "success",
    role = "sales",
    agents = [] as string[],
    failed = [] as string[],
    durationMs = null as number | null,
  } = {},
) {
  return auditEvent(id, "chat", {
    created_at: at,
    status,
    role,
    resource: `conv-${id}`,
    detail: {
      agents,
      agent_status: Object.fromEntries(
        agents.map((agent) => [agent, failed.includes(agent) ? "failed" : "completed"]),
      ),
      access_denied: status === "denied" ? ["operations"] : [],
      duration_ms: durationMs,
    },
  });
}

const SOURCE: UsageSource = {
  chat: [
    turn(1, local(12, 7, 23), { agents: ["sales"], durationMs: 1000 }), // before the range
    turn(2, local(12, 8, 10), { agents: ["sales"], durationMs: 40_000 }),
    turn(3, local(12, 8, 11), { agents: ["sales"], durationMs: 20_000 }),
    turn(4, local(12, 10), {
      status: "failure",
      role: "fin",
      agents: ["sales", "finance"],
      failed: ["finance"],
      durationMs: 90_000,
    }),
    turn(5, local(12, 12, 14), { status: "denied" }),
    turn(6, local(12, 14, 8), {
      role: null as unknown as string,
      agents: ["knowledge"],
      durationMs: 60_000,
    }),
  ],
  denials: [
    auditEvent(10, "access_denied", { created_at: local(12, 1) }),
    auditEvent(11, "access_denied", { created_at: local(12, 9) }),
    auditEvent(12, "access_denied", { created_at: local(12, 13) }),
  ],
  injections: [],
  ratings: [
    feedbackEntry(20, { rating: "up", updated_at: local(12, 9) }),
    feedbackEntry(21, { rating: "down", updated_at: local(12, 13) }),
    feedbackEntry(22, { rating: "down", updated_at: local(12, 1) }),
    // Given before the range, changed inside it: counted, like the API's since.
    feedbackEntry(23, { rating: "up", created_at: local(12, 1), updated_at: local(12, 11) }),
  ],
  partial: [],
};

describe("usage ranges", () => {
  it("starts a range at local midnight, counting today as a whole day", () => {
    expect(rangeStart("7d", NOW)).toEqual(new Date(2026, 11, 8));
    expect(rangeStart("30d", NOW)).toEqual(new Date(2026, 10, 15));
    expect(rangeStart("90d", NOW)).toEqual(new Date(2026, 8, 16));
  });

  it("buckets by day, one column for each day of the range", () => {
    const usage = summarizeUsage("7d", SOURCE, NOW);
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
    const source = { ...SOURCE, chat: [turn(30, local(9, 15)), turn(31, local(9, 17))] };
    const usage = summarizeUsage("90d", source, NOW);

    expect(usage.bucket).toBe("week");
    expect(usage.periods).toHaveLength(14);
    // The first week starts on Monday, Sep 14, before the range does.
    expect(usage.periods[0]).toMatchObject({
      key: "2026-09-14",
      label: "Week of Sep 14",
      longLabel: "Sep 16 to Sep 20",
      turns: 1, // Sep 15 is outside the range
    });
    expect(usage.periods.at(-2)!.longLabel).toBe("Dec 7 to Dec 13");
    // The current week has only today in it.
    expect(usage.periods.at(-1)!.longLabel).toBe("Mon, Dec 14");
  });
});

describe("usage figures", () => {
  const usage = summarizeUsage("7d", SOURCE, NOW);

  it("counts turns in the range by how they ended", () => {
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

  it("counts each agent's turns and failures, timing it on the turns it answered alone", () => {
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
      runs: 3,
      failedRuns: 0,
      time: { count: 2, medianMs: 20_000, p90Ms: 40_000, slowestMs: 40_000 },
    });
    expect(byId.finance).toMatchObject({ runs: 1, failedRuns: 1, time: null });
    expect(usage.multiAgent).toEqual({
      turns: 1,
      time: { count: 1, medianMs: 90_000, p90Ms: 90_000, slowestMs: 90_000 },
    });
  });

  it("times every turn that has a duration and keeps the slowest for its link", () => {
    expect(usage.time).toEqual({ count: 4, medianMs: 40_000, p90Ms: 90_000, slowestMs: 90_000 });
    expect(usage.slowest?.id).toBe(4);
  });

  it("ranks the roles that asked, naming a missing role", () => {
    expect(usage.roles).toEqual([
      { role: "sales", label: "Sales", turns: 3 },
      { role: "fin", label: "Finance", turns: 1 },
      { role: "", label: "No role", turns: 1 },
    ]);
  });

  it("counts ratings given or changed in the range, and denials in it", () => {
    expect(usage).toMatchObject({ helpful: 2, notHelpful: 1, denials: 2, injections: 0 });
  });

  it("passes on which reads stopped short", () => {
    const partial = summarizeUsage("7d", { ...SOURCE, partial: ["chat"] }, NOW);
    expect(partial.partial).toEqual(["chat"]);
  });

  it("copes with a range that has nothing in it", () => {
    const empty = summarizeUsage(
      "7d",
      { chat: [], denials: [], injections: [], ratings: [], partial: [] },
      NOW,
    );
    expect(empty).toMatchObject({ turns: 0, time: null, slowest: null, roles: [] });
    expect(empty.periods).toHaveLength(7);
  });
});

describe("usage formatting", () => {
  it("takes nearest-rank percentiles", () => {
    expect(summarizeDurations([10, 1, 9, 2, 8, 3, 7, 4, 6, 5])).toEqual({
      count: 10,
      medianMs: 5,
      p90Ms: 9,
      slowestMs: 10,
    });
    expect(summarizeDurations([])).toBeNull();
  });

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
