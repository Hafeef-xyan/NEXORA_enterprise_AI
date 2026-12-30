/**
 * The audit log, on the client: its URL filters, the words for each
 * action and status, and a one-line summary of each event.
 *
 * Action names mirror the backend's record_event() calls; an action
 * the backend adds later still shows, under its own name.
 */
import { z } from "zod";

import { roleLabel } from "@/features/auth/permissions";
import type { Schema } from "@/lib/api/client";
import type { Status } from "@/ui";

import { formatWeekday, parseDay } from "./days";

export type AuditEvent = Schema<"AuditEvent">;

export const AUDIT_PAGE_SIZE = 100;

export const ACTIONS = {
  chat: "Chat turn",
  tool_call: "Tool call",
  knowledge_search: "Document search",
  document_search: "Document search (MCP)",
  sensitive_data_confirmation: "Contact details choice",
  prompt_injection_suspected: "Suspected prompt injection",
  access_denied: "Access denied",
  feedback: "Answer rated",
  conversation_delete: "Conversation deleted",
  data_read: "Table read",
  login: "Sign-in",
  logout: "Sign-out",
  logout_all: "Signed out everywhere",
  token_reuse: "Refresh token reused",
  password_change: "Password change",
  password_set: "Password set",
  account_enabled: "Account enabled",
  account_disabled: "Account disabled",
  sale_recorded: "Sale recorded",
  sale_cancelled: "Sale cancelled",
  sale_refunded: "Sale refunded",
  email_changed: "Email changed",
  role_changed: "Role changed",
  employee_added: "Employee added",
  employee_updated: "Employee record changed",
  employee_leaving: "Employee leaving",
  employee_returned: "Employee brought back",
} as const satisfies Record<string, string>;

export function actionLabel(action: string): string {
  return (ACTIONS as Record<string, string>)[action] ?? action;
}

const STATUSES = {
  success: { label: "Success", status: "good" },
  failure: { label: "Failed", status: "trouble" },
  denied: { label: "Denied", status: "trouble" },
  flagged: { label: "Flagged", status: "attention" },
} as const satisfies Record<string, { label: string; status: Status }>;

export type AuditStatus = keyof typeof STATUSES;
export const STATUS_OPTIONS = Object.keys(STATUSES) as AuditStatus[];

export function statusOf(status: string): { label: string; status: Status } {
  return (
    (STATUSES as Record<string, { label: string; status: Status }>)[status] ?? {
      label: status,
      status: "attention",
    }
  );
}

export const SINCE = {
  "1h": { label: "Last hour", ms: 60 * 60 * 1000 },
  "24h": { label: "Last 24 hours", ms: 24 * 60 * 60 * 1000 },
  "7d": { label: "Last 7 days", ms: 7 * 24 * 60 * 60 * 1000 },
  "30d": { label: "Last 30 days", ms: 30 * 24 * 60 * 60 * 1000 },
} as const;

export type SinceKey = keyof typeof SINCE;

/** A preset, or the day the log starts from ("2026-12-08", local
 * midnight): Usage links in with the exact day its range starts on. */
export type Since = SinceKey | (string & {});

function isSinceKey(value: string): value is SinceKey {
  return Object.hasOwn(SINCE, value);
}

/** When the log starts for this `since`, or undefined for a bad value. */
export function sinceDate(since: Since, now: number): Date | undefined {
  if (isSinceKey(since)) return new Date(now - SINCE[since].ms);
  return parseDay(since) ?? undefined;
}

/** "Last 7 days", or "Since Mon, Dec 8". */
export function sinceLabel(since: Since): string {
  if (isSinceKey(since)) return SINCE[since].label;
  const day = parseDay(since);
  return day ? `Since ${formatWeekday(day)}` : since;
}

// The router keeps "1" as a string in the URL, but a hand-typed ?user=1
// arrives as a number: accept both.
const text = z
  .union([z.string(), z.number()])
  .transform((value) => String(value).trim())
  .pipe(z.string().min(1))
  .optional()
  .catch(undefined);

/** The audit log's query string: shareable, and parsed by the page
 * itself, so bad values are dropped rather than breaking the screen. */
export const auditSearch = z.object({
  user: text,
  action: text,
  status: text,
  since: z
    .string()
    .refine((value) => isSinceKey(value) || parseDay(value) !== null)
    .transform((value) => value as Since)
    .optional()
    .catch(undefined),
  /** A conversation id, tool or table: what the events were about. */
  resource: text,
  /** One API request: a chat turn and the events it caused. */
  request: text,
  /** The event open in the side panel. */
  event: z.coerce.number().int().positive().optional().catch(undefined),
});

export type AuditSearch = z.infer<typeof auditSearch>;
export type AuditFilters = Omit<AuditSearch, "event">;

export const FILTER_KEYS = ["user", "action", "status", "since", "resource", "request"] as const;

export function filtersOf(search: AuditSearch): AuditFilters {
  return Object.fromEntries(FILTER_KEYS.map((key) => [key, search[key]])) as AuditFilters;
}

export function hasFilters(search: AuditSearch): boolean {
  return FILTER_KEYS.some((key) => search[key] !== undefined);
}

/** The API's query parameters for these filters. `now` fixes "since". */
export function auditQuery(filters: AuditFilters, now: number) {
  return {
    user_id: filters.user,
    action: filters.action,
    status: filters.status,
    since: filters.since ? sinceDate(filters.since, now)?.toISOString() : undefined,
    resource: filters.resource,
    request_id: filters.request,
  };
}

/** Which kind of thing an event's resource names. */
export function resourceKind(event: Pick<AuditEvent, "action" | "resource">): string | null {
  if (!event.resource) return null;
  switch (event.action) {
    case "chat":
    case "knowledge_search":
    case "feedback":
    case "conversation_delete":
    case "sensitive_data_confirmation":
    case "prompt_injection_suspected":
      return "Conversation";
    case "tool_call":
    case "document_search":
      return "Tool";
    case "data_read":
      return "Table";
    case "logout":
    case "token_reuse":
      return "Session";
    case "access_denied":
      return event.resource.includes(" /") ? "Request" : "Conversation";
    default:
      return "Resource";
  }
}

const str = (value: unknown): string | null =>
  typeof value === "string" && value.trim() ? value.trim() : null;

const strings = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];

/** What happened, in one line, for the table. */
export function eventSummary(event: AuditEvent): string {
  const detail = event.detail;
  switch (event.action) {
    case "chat":
    case "prompt_injection_suspected":
      return str(detail.question) ?? "";
    case "knowledge_search":
    case "document_search":
      return str(detail.query) ?? "";
    case "tool_call":
      return [event.resource, str(detail.error) ?? str(detail.required_permission)]
        .filter(Boolean)
        .join(" · ");
    case "data_read": {
      const rows =
        typeof detail.rows === "number"
          ? `${detail.rows} ${detail.rows === 1 ? "row" : "rows"}`
          : null;
      return [event.resource, rows].filter(Boolean).join(" · ");
    }
    case "access_denied": {
      const domains = strings(detail.domains);
      if (domains.length) return `Asked for ${domains.join(", ")}`;
      return [event.resource, str(detail.required_permission)].filter(Boolean).join(" · ");
    }
    case "feedback":
      return detail.rating === "down" ? "Not helpful" : detail.rating === "up" ? "Helpful" : "";
    case "sensitive_data_confirmation":
      return detail.approved === true ? "Shown" : detail.approved === false ? "Kept hidden" : "";
    default:
      return str(detail.reason) ?? str(detail.by) ?? "";
  }
}

/** "vikram.shetty.1", with the role in words when known. */
export function actorLabel(event: Pick<AuditEvent, "username" | "user_id">): string {
  return event.username ?? (event.user_id ? `User ${event.user_id}` : "Unknown");
}

export function actorRole(event: Pick<AuditEvent, "role">): string | null {
  return event.role ? roleLabel(event.role) : null;
}

export function requestIdOf(event: AuditEvent): string | null {
  return str(event.detail.request_id);
}

const dateTime = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

const fullDateTime = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "medium",
});

const timeOfDay = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export function formatTimeOfDay(iso: string): string {
  return timeOfDay.format(new Date(iso));
}

export function formatEventTime(iso: string): string {
  return dateTime.format(new Date(iso));
}

export function formatFullTime(iso: string): string {
  return fullDateTime.format(new Date(iso));
}

/** A long id, shortened for a chip; the full one stays in the title. */
export function shortId(id: string): string {
  return id.length > 12 ? `${id.slice(0, 8)}…` : id;
}
