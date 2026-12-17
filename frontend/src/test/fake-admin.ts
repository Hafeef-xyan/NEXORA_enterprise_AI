import { http, HttpResponse } from "msw";

import type { AuditEvent } from "@/features/admin/audit";
import type { FeedbackEntry } from "@/features/admin/queries";

import { apiError } from "./fake-backend";
import { server } from "./server";
import { usageSummary } from "./fake-usage";

type Row = Record<string, string | number | boolean | null>;

/** An audit event as the API sends it. */
export function auditEvent(
  id: number,
  action: string,
  overrides: Partial<AuditEvent> = {},
): AuditEvent {
  return {
    id,
    created_at: new Date(Date.UTC(2026, 11, 14, 1, 0, id)).toISOString(),
    user_id: "1",
    username: "vikram.shetty.1",
    role: "sales",
    action,
    resource: null,
    status: "success",
    ip_address: null,
    detail: {},
    ...overrides,
  };
}

export function feedbackEntry(id: number, overrides: Partial<FeedbackEntry> = {}): FeedbackEntry {
  return {
    id,
    rating: "down",
    comment: null,
    question: "How many days of annual leave do employees get?",
    answer: "Employees get **18 working days** a year (Source 2, Page 1).",
    user_id: "1",
    conversation_id: "conv-1",
    message_id: `msg-${id}`,
    created_at: new Date(Date.UTC(2026, 11, 14, 2, 0, id)).toISOString(),
    updated_at: new Date(Date.UTC(2026, 11, 14, 2, 0, id)).toISOString(),
    ...overrides,
  };
}

export const READY = {
  status: "ok",
  components: {
    database: { status: "ok", latency_ms: 4 },
    pgvector: { status: "ok", version: "0.8.6", chunks: 296, latency_ms: 9 },
    ollama: { status: "ok", models: ["qwen2.5:14b-instruct-q4_K_M", "qwen3:8b"], latency_ms: 38 },
    mcp: { status: "ok", tools: 20, latency_ms: 61 },
    rag: { status: "ok", reranker: "BAAI/bge-reranker-v2-m3", latency_ms: 1 },
    redis: { status: "ok", mode: "in-memory (REDIS_URL not set)", latency_ms: 0 },
  },
};

const param = (url: URL, name: string) => url.searchParams.get(name) ?? undefined;

/**
 * The admin API in memory: the audit log with its filters, feedback,
 * health and the raw tables. Returns what the screens asked for, so
 * tests can check the filters really reached the API.
 */
export function fakeAdmin({
  events = [],
  feedback = [],
  readiness = { status: 200, body: READY as unknown },
  tables = {},
}: {
  events?: AuditEvent[];
  feedback?: FeedbackEntry[];
  readiness?: { status: number; body: unknown } | "network-error";
  tables?: Record<string, Row[]>;
} = {}) {
  const calls = {
    audit: [] as URL[],
    feedback: [] as URL[],
    reads: [] as URL[],
    usage: [] as URL[],
  };
  const newestFirst = [...events].sort((a, b) => b.id - a.id);

  server.use(
    http.get("*/api/v1/admin/audit", ({ request }) => {
      const url = new URL(request.url);
      calls.audit.push(url);
      const since = param(url, "since");
      const matches = newestFirst.filter(
        (event) =>
          (!param(url, "user_id") || event.user_id === param(url, "user_id")) &&
          (!param(url, "action") || event.action === param(url, "action")) &&
          (!param(url, "status") || event.status === param(url, "status")) &&
          (!param(url, "resource") || event.resource === param(url, "resource")) &&
          (!param(url, "request_id") || event.detail.request_id === param(url, "request_id")) &&
          (!since || Date.parse(event.created_at) >= Date.parse(since)),
      );
      const offset = Number(param(url, "offset") ?? 0);
      const limit = Number(param(url, "limit") ?? 100);
      return HttpResponse.json(matches.slice(offset, offset + limit));
    }),
    http.get("*/api/v1/admin/feedback", ({ request }) => {
      const url = new URL(request.url);
      calls.feedback.push(url);
      const rating = param(url, "rating");
      // Like the API: since is about when a rating was given or changed.
      const since = param(url, "since");
      const offset = Number(param(url, "offset") ?? 0);
      const limit = Number(param(url, "limit") ?? 100);
      return HttpResponse.json(
        [...feedback]
          .sort((a, b) => b.id - a.id)
          .filter((entry) => !rating || entry.rating === rating)
          .filter((entry) => !since || Date.parse(entry.updated_at) >= Date.parse(since))
          .slice(offset, offset + limit),
      );
    }),
    http.get("*/api/v1/admin/usage/summary", ({ request }) => {
      const url = new URL(request.url);
      calls.usage.push(url);
      return HttpResponse.json(
        usageSummary(events, feedback, param(url, "start_date")!, param(url, "end_date")!),
      );
    }),
    http.get("*/api/v1/health/ready", () =>
      readiness === "network-error"
        ? HttpResponse.error()
        : HttpResponse.json(readiness.body as object, { status: readiness.status }),
    ),
    http.get("*/api/v1/health", () =>
      HttpResponse.json({
        status: "ok",
        service: "NEXORA Enterprise AI Platform",
        version: "1.0.0",
      }),
    ),
    http.get("*/api/v1/data/tables", () =>
      HttpResponse.json({ count: Object.keys(tables).length, tables: Object.keys(tables) }),
    ),
    http.get("*/api/v1/data/:table", ({ request, params }) => {
      const url = new URL(request.url);
      calls.reads.push(url);
      const rows = tables[params.table as string];
      if (!rows) return apiError(400, "bad_request", "Table does not exist");
      const where = JSON.parse(param(url, "filters") ?? "{}") as Record<string, string>;
      const columns = param(url, "columns")?.split(",");
      const offset = Number(param(url, "offset") ?? 0);
      const limit = Number(param(url, "limit") ?? 50);
      const data = rows
        .filter((row) => Object.entries(where).every(([key, value]) => String(row[key]) === value))
        .slice(offset, offset + limit)
        .map((row) =>
          columns ? Object.fromEntries(columns.map((column) => [column, row[column]])) : row,
        );
      return HttpResponse.json({ table: params.table, count: data.length, data });
    }),
  );

  return calls;
}
