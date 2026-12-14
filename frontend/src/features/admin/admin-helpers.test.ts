import { auditEvent } from "@/test/fake-admin";

import { auditQuery, auditSearch, eventSummary, filtersOf, resourceKind } from "./audit";
import { parseReadiness, parseTablePage } from "./parse";

describe("audit filters", () => {
  it("keeps good values from the address and drops bad ones", () => {
    expect(
      auditSearch.parse({ user: 1, action: "chat", since: "forever", event: "12", status: "" }),
    ).toEqual({ user: "1", action: "chat", since: undefined, event: 12, status: undefined });
  });

  it("turns a time range into the API's since", () => {
    const now = Date.UTC(2026, 11, 14, 12, 0, 0);
    const query = auditQuery(filtersOf(auditSearch.parse({ since: "24h", request: "req-1" })), now);
    expect(query).toMatchObject({
      since: "2026-12-13T12:00:00.000Z",
      request_id: "req-1",
      user_id: undefined,
    });
  });
});

describe("event summaries", () => {
  it("says what each kind of event was about", () => {
    expect(eventSummary(auditEvent(1, "chat", { detail: { question: "Revenue in Kochi?" } }))).toBe(
      "Revenue in Kochi?",
    );
    expect(
      eventSummary(auditEvent(2, "data_read", { resource: "sales_orders", detail: { rows: 50 } })),
    ).toBe("sales_orders · 50 rows");
    expect(
      eventSummary(auditEvent(6, "data_read", { resource: "users", detail: { rows: 1 } })),
    ).toBe("users · 1 row");
    expect(eventSummary(auditEvent(3, "access_denied", { detail: { domains: ["finance"] } }))).toBe(
      "Asked for finance",
    );
    expect(eventSummary(auditEvent(4, "login", { detail: { reason: "wrong password" } }))).toBe(
      "wrong password",
    );
    expect(
      resourceKind(auditEvent(5, "access_denied", { resource: "GET /api/v1/data/tables" })),
    ).toBe("Request");
  });
});

describe("health and table parsing", () => {
  it("reads the readiness body in a fixed order, unknown components last", () => {
    const readiness = parseReadiness({
      status: "unavailable",
      components: {
        queue: { status: "ok", latency_ms: 2 },
        redis: { status: "ok", mode: "redis", latency_ms: 1 },
        database: { status: "error", reason: "timed out", latency_ms: 5000 },
      },
    });
    expect(readiness?.ready).toBe(false);
    expect(readiness?.components.map((c) => [c.name, c.ok, c.reason ?? c.facts.join()])).toEqual([
      ["database", false, "timed out"],
      ["redis", true, "redis"],
      ["queue", true, ""],
    ]);
    expect(parseReadiness({ detail: "Not Found" })).toBeNull();
  });

  it("keeps a page's columns in the API's order", () => {
    expect(parseTablePage({ data: [{ id: 1, meta: { a: 1 }, note: null }] })).toEqual({
      columns: ["id", "meta", "note"],
      rows: [{ id: 1, meta: '{"a":1}', note: null }],
    });
    expect(parseTablePage({ data: [] })).toEqual({ columns: [], rows: [] });
  });
});
