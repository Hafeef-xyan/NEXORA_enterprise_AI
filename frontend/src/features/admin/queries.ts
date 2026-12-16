import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api, unwrap, type Schema } from "@/lib/api/client";
import { apiErrorFromResponse, isAbortError, toApiError } from "@/lib/api/errors";
import type { paths } from "@/lib/api/schema";

import { AUDIT_PAGE_SIZE, auditQuery, type AuditEvent, type AuditFilters } from "./audit";
import { dayKey } from "./days";
import { parseReadiness, parseTablePage, type TableQuery } from "./parse";
import { MAX_EVENTS, rangeStart, type RangeKey, type UsageSource } from "./usage";

export type FeedbackEntry = Schema<"FeedbackEntry">;
export type FeedbackRating = "up" | "down";

type AuditQuery = Omit<
  NonNullable<paths["/api/v1/admin/audit"]["get"]["parameters"]["query"]>,
  "limit" | "offset"
>;

export const adminKeys = {
  audit: (filters: AuditFilters) => ["admin", "audit", filters] as const,
  request: (requestId: string) => ["admin", "audit", "request", requestId] as const,
  feedback: (rating: FeedbackRating | undefined) => ["admin", "feedback", rating ?? "all"] as const,
  raters: ["admin", "feedback", "raters"] as const,
  auditUsers: ["admin", "audit", "users"] as const,
  turn: (feedbackId: number) => ["admin", "feedback", feedbackId, "turn"] as const,
  usage: (range: RangeKey, from: string) => ["admin", "usage", range, from] as const,
  readiness: ["admin", "health", "ready"] as const,
  liveness: ["admin", "health", "live"] as const,
  tables: ["admin", "data", "tables"] as const,
  columns: (table: string) => ["admin", "data", table, "columns"] as const,
  rows: (query: TableQuery) => ["admin", "data", query.table, "rows", query] as const,
};

function listAudit(query: AuditQuery, limit: number, offset: number, signal: AbortSignal) {
  return unwrap(
    api.GET("/api/v1/admin/audit", { params: { query: { ...query, limit, offset } }, signal }),
  );
}

/** The audit log, newest first, a page at a time. */
export function useAuditEvents(filters: AuditFilters) {
  return useInfiniteQuery({
    queryKey: adminKeys.audit(filters),
    queryFn: ({ pageParam, signal }) =>
      listAudit(auditQuery(filters, Date.now()), AUDIT_PAGE_SIZE, pageParam, signal),
    initialPageParam: 0,
    getNextPageParam: (lastPage, pages) =>
      lastPage.length < AUDIT_PAGE_SIZE ? undefined : pages.length * AUDIT_PAGE_SIZE,
    placeholderData: keepPreviousData,
  });
}

/** Every event one API request wrote: a chat turn with its tool calls
 * and document searches. */
export function useRequestEvents(requestId: string | null) {
  return useQuery({
    queryKey: adminKeys.request(requestId ?? ""),
    queryFn: ({ signal }) => listAudit({ request_id: requestId ?? undefined }, 500, 0, signal),
    enabled: requestId !== null,
  });
}

/** Rated answers, newest first. */
export function useFeedback(rating: FeedbackRating | undefined) {
  return useInfiniteQuery({
    queryKey: adminKeys.feedback(rating),
    queryFn: ({ pageParam, signal }) =>
      unwrap(
        api.GET("/api/v1/admin/feedback", {
          params: { query: { rating, limit: AUDIT_PAGE_SIZE, offset: pageParam } },
          signal,
        }),
      ),
    initialPageParam: 0,
    getNextPageParam: (lastPage, pages) =>
      lastPage.length < AUDIT_PAGE_SIZE ? undefined : pages.length * AUDIT_PAGE_SIZE,
    placeholderData: keepPreviousData,
  });
}

const USAGE_PAGE_SIZE = 500;

/** Every item a paged list holds, up to MAX_EVENTS. */
async function readAll<T>(
  page: (limit: number, offset: number) => Promise<T[]>,
): Promise<{ items: T[]; partial: boolean }> {
  const items: T[] = [];
  for (let offset = 0; offset < MAX_EVENTS; offset += USAGE_PAGE_SIZE) {
    const next = await page(USAGE_PAGE_SIZE, offset);
    items.push(...next);
    if (next.length < USAGE_PAGE_SIZE) return { items, partial: false };
  }
  return { items, partial: true };
}

/** What the Usage screen counts for a range: chat turns, denials,
 * suspected prompt injections and ratings since the range's first day.
 * `readAt` is when the read started, the "now" the figures are for. */
export function useUsageSource(range: RangeKey) {
  const from = rangeStart(range, new Date());
  return useQuery({
    queryKey: adminKeys.usage(range, dayKey(from)),
    queryFn: async ({ signal }) => {
      const readAt = new Date();
      const since = from.toISOString();
      const audit = (action: string) =>
        readAll((limit, offset) => listAudit({ action, since }, limit, offset, signal));
      const [chat, denials, injections, ratings] = await Promise.all([
        audit("chat"),
        audit("access_denied"),
        audit("prompt_injection_suspected"),
        readAll((limit, offset) =>
          unwrap(
            api.GET("/api/v1/admin/feedback", {
              params: { query: { since, limit, offset } },
              signal,
            }),
          ),
        ),
      ]);
      const reads = { chat, denials, injections, ratings };
      const source: UsageSource = {
        chat: chat.items,
        denials: denials.items,
        injections: injections.items,
        ratings: ratings.items,
        partial: (Object.keys(reads) as (keyof typeof reads)[]).filter((key) => reads[key].partial),
      };
      // The range travels with its figures: while a new range loads,
      // the old figures stay on screen labelled as what they are.
      return { source, readAt, range };
    },
    staleTime: 60_000,
    // A new range keeps the old figures on screen, dimmed, until the
    // new ones arrive: no skeleton flash, no layout jump.
    placeholderData: keepPreviousData,
  });
}

export type Rater = Pick<AuditEvent, "username" | "role">;

/** Everyone with events in the audit log, most recently active first:
 * the choices for the audit log's user filter. */
export function useAuditUsers() {
  return useQuery({
    queryKey: adminKeys.auditUsers,
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/audit/users", { signal })),
    staleTime: 60_000,
  });
}

/**
 * Who rated: the feedback API gives user ids only, and every rating
 * also writes a "feedback" audit event with the username and role.
 */
export function useRaters() {
  return useQuery({
    queryKey: adminKeys.raters,
    queryFn: async ({ signal }) => {
      const events = await listAudit({ action: "feedback" }, 500, 0, signal);
      const raters = new Map<string, Rater>();
      for (const event of events) {
        if (event.user_id && !raters.has(event.user_id)) {
          raters.set(event.user_id, { username: event.username, role: event.role });
        }
      }
      return raters;
    },
    staleTime: 60_000,
  });
}

/**
 * The chat turn a rating is about: the audit log's chat event for that
 * conversation and user, with the same question, written before the
 * rating. Null when the log has none.
 */
export function useRatedTurn(entry: FeedbackEntry | null) {
  return useQuery({
    queryKey: adminKeys.turn(entry?.id ?? 0),
    queryFn: async ({ signal }) => {
      if (!entry) return null;
      const turns = await listAudit(
        { action: "chat", resource: entry.conversation_id, user_id: entry.user_id },
        500,
        0,
        signal,
      );
      const rated = Date.parse(entry.created_at);
      const before = turns.filter((turn) => Date.parse(turn.created_at) <= rated);
      return before.find((turn) => turn.detail.question === entry.question) ?? null;
    },
    enabled: entry !== null,
  });
}

/** The readiness check. A 503 still carries every component's status,
 * so it is a result to show, not an error. */
export function useReadiness() {
  return useQuery({
    queryKey: adminKeys.readiness,
    queryFn: async ({ signal }) => {
      const result = await api.GET("/api/v1/health/ready", { signal }).catch((error: unknown) => {
        if (isAbortError(error)) throw error;
        throw toApiError(error);
      });
      const readiness = parseReadiness(result.data ?? result.error);
      if (!readiness) throw apiErrorFromResponse(result.response, result.error);
      return { ...readiness, checkedAt: Date.now() };
    },
    refetchInterval: 30_000,
    retry: false,
  });
}

export function useLiveness() {
  return useQuery({
    queryKey: adminKeys.liveness,
    queryFn: async ({ signal }) => {
      const info = ((await unwrap(api.GET("/api/v1/health", { signal }))) ?? {}) as Record<
        string,
        unknown
      >;
      return {
        service: typeof info.service === "string" ? info.service : null,
        version: typeof info.version === "string" ? info.version : null,
      };
    },
    staleTime: Infinity,
    retry: false,
  });
}

export function useTables() {
  return useQuery({
    queryKey: adminKeys.tables,
    queryFn: async ({ signal }) => {
      const body = (await unwrap(api.GET("/api/v1/data/tables", { signal }))) as {
        tables?: unknown;
      } | null;
      const tables = Array.isArray(body?.tables)
        ? body.tables.filter((name): name is string => typeof name === "string")
        : [];
      return tables.sort((a, b) => a.localeCompare(b));
    },
    staleTime: Infinity,
  });
}

async function readTable(query: TableQuery, signal: AbortSignal) {
  const filters = Object.keys(query.where).length ? JSON.stringify(query.where) : undefined;
  const body = await unwrap(
    api.GET("/api/v1/data/{table_name}", {
      params: {
        path: { table_name: query.table },
        query: {
          columns: query.columns.length ? query.columns.join(",") : undefined,
          filters,
          limit: query.size,
          offset: query.page * query.size,
        },
      },
      signal,
    }),
  );
  return parseTablePage(body);
}

/** One page of a table. Every read is written to the audit log, so a
 * page is read once and never again behind the person's back. */
export function useTableRows(query: TableQuery | null) {
  return useQuery({
    queryKey: adminKeys.rows(query ?? { table: "", columns: [], where: {}, page: 0, size: 0 }),
    queryFn: async ({ signal, client }) => {
      const page = await readTable(query!, signal);
      // An unrestricted page names every column: remember them for the
      // column and filter pickers.
      if (query!.columns.length === 0 && page.columns.length > 0) {
        client.setQueryData(adminKeys.columns(query!.table), page.columns);
      }
      return page;
    },
    enabled: query !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: false,
  });
}

/**
 * A table's columns. The API has no schema endpoint: they come from an
 * unrestricted page (see useTableRows), or, when none has been read,
 * from a one-row read, which is audited like any other.
 */
export function useTableColumns(table: string | null, enabled: boolean) {
  return useQuery({
    queryKey: adminKeys.columns(table ?? ""),
    queryFn: async ({ signal }) =>
      (await readTable({ table: table!, columns: [], where: {}, page: 0, size: 1 }, signal))
        .columns,
    enabled: table !== null && enabled,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: false,
  });
}
