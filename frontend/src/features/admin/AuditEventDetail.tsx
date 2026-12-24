import { Link } from "@tanstack/react-router";
import { CircleCheck } from "lucide-react";
import type { ReactNode } from "react";

import { agentLabel, formatDuration } from "@/features/assistant/format";
import { cx } from "@/lib/cx";
import { AgentBadge, Notice, SkeletonText, StatusBadge } from "@/ui";

import {
  actionLabel,
  actorLabel,
  actorRole,
  eventSummary,
  formatFullTime,
  formatTimeOfDay,
  requestIdOf,
  resourceKind,
  shortId,
  statusOf,
  type AuditEvent,
} from "./audit";
import { useRequestEvents } from "./queries";

const linkClass =
  "text-ui font-medium text-brand underline-offset-2 hover:underline focus-visible:underline";

/** Success is the usual case: said quietly, so the rest stands out. */
export function EventStatus({ status }: { status: string }) {
  if (status === "success") {
    return (
      <span className="inline-flex items-center gap-1 text-label text-ink-3">
        <CircleCheck aria-hidden="true" className="size-3.5 text-good" />
        Success
      </span>
    );
  }
  const { label, status: tone } = statusOf(status);
  return <StatusBadge status={tone}>{label}</StatusBadge>;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-label font-semibold tracking-wide text-ink-3 uppercase">{title}</h3>
      {children}
    </section>
  );
}

function Facts({ rows }: { rows: Array<[string, ReactNode]> }) {
  const shown = rows.filter(([, value]) => value !== null && value !== undefined && value !== "");
  if (shown.length === 0) return null;
  return (
    <dl className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-x-4 gap-y-2.5 text-ui">
      {shown.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-ink-3">{label}</dt>
          <dd className="min-w-0 break-words text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const Mono = ({ children }: { children: ReactNode }) => (
  <span className="font-mono text-caption break-all">{children}</span>
);

function Json({ value }: { value: unknown }) {
  return (
    <pre className="max-h-64 overflow-auto rounded-md bg-sunk px-3 py-2 font-mono text-caption whitespace-pre-wrap break-all text-ink-2">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

const text = (value: unknown): string | null =>
  typeof value === "string" && value.trim() ? value : null;
const list = (value: unknown): string[] =>
  Array.isArray(value)
    ? value.map((item) => (typeof item === "string" ? item : JSON.stringify(item)))
    : [];
const yesNo = (value: unknown, yes: string, no: string) =>
  value === true ? yes : value === false ? no : null;

const STRATEGIES: Record<string, string> = {
  single: "One agent",
  parallel: "Agents in parallel",
  sequential: "Agents in sequence",
  small_talk: "Small talk, no agent",
  none: "No agent",
};

const AGENT_STATUS: Record<string, string> = {
  completed: "done",
  failed: "failed",
  skipped: "skipped",
  denied: "not allowed",
};

/** What the event recorded, in words, by action. */
function actionFacts(event: AuditEvent): Array<[string, ReactNode]> {
  const d = event.detail;
  switch (event.action) {
    case "chat": {
      const status = (d.agent_status ?? {}) as Record<string, unknown>;
      const agents = list(d.agents);
      return [
        ["Question", text(d.question)],
        [
          "Agents",
          agents.length ? (
            <span className="flex flex-wrap gap-1.5">
              {agents.map((agent) => (
                <AgentBadge key={agent} agent={agent}>
                  {agentLabel(agent)}
                  {typeof status[agent] === "string" &&
                    ` · ${AGENT_STATUS[status[agent] as string] ?? (status[agent] as string)}`}
                </AgentBadge>
              ))}
            </span>
          ) : null,
        ],
        ["Plan", text(d.strategy) && (STRATEGIES[d.strategy as string] ?? (d.strategy as string))],
        ["Took", typeof d.duration_ms === "number" ? formatDuration(d.duration_ms) : null],
        ["Not allowed", list(d.access_denied).map(agentLabel).join(", ") || null],
        ["Error", text(d.error)],
      ];
    }
    case "tool_call":
      return [
        ["Domain", text(d.domain) && agentLabel(d.domain as string)],
        ["Arguments", d.arguments === undefined ? null : <Json value={d.arguments} />],
        ["Took", typeof d.duration_ms === "number" ? formatDuration(d.duration_ms) : null],
        ["Contact details", yesNo(d.pii_masked, "Masked", "Shown")],
        [
          "Permission",
          text(d.required_permission) && <Mono>{d.required_permission as string}</Mono>,
        ],
        ["Called from", text(d.source)],
        ["Error", text(d.error)],
      ];
    case "knowledge_search":
    case "document_search": {
      const grounding = (d.grounding ?? null) as Record<string, unknown> | null;
      const unsupported = [
        ...list(grounding?.unsupported_numbers),
        ...list(grounding?.unknown_citations),
      ];
      return [
        ["Query", text(d.query)],
        ["Passages found", typeof d.retrieved_count === "number" ? d.retrieved_count : null],
        [
          "Grounding",
          grounding === null
            ? null
            : grounding.grounded === true
              ? "Checked against the sources"
              : `Not backed by the sources${unsupported.length ? `: ${unsupported.join(", ")}` : ""}`,
        ],
        ["Documents", list(d.sources ?? d.documents).join(", ") || null],
        [
          "Asked from",
          d.via === "rag_endpoint"
            ? "Document search screen"
            : event.action === "knowledge_search"
              ? "Assistant"
              : null,
        ],
        ["Error", text(d.error)],
      ];
    }
    case "data_read":
      return [
        ["Columns", d.columns === null ? "All" : list(d.columns).join(", ") || null],
        ["Filters", d.filters ? <Json value={d.filters} /> : "None"],
        ["Rows returned", typeof d.rows === "number" ? d.rows : null],
        [
          "Page",
          typeof d.offset === "number" && typeof d.limit === "number"
            ? `Rows ${d.offset + 1} to ${d.offset + d.limit}`
            : null,
        ],
      ];
    case "access_denied":
      return [
        [
          "Permission",
          text(d.required_permission) && <Mono>{d.required_permission as string}</Mono>,
        ],
        ["Agents refused", list(d.domains).map(agentLabel).join(", ") || null],
        ["Question", text(d.question)],
      ];
    case "prompt_injection_suspected":
      return [
        ["Question", text(d.question)],
        ["Signals", list(d.signals).join(", ") || null],
      ];
    case "feedback":
      return [
        ["Rating", d.rating === "down" ? "Not helpful" : d.rating === "up" ? "Helpful" : null],
        ["Message", text(d.message_id) && <Mono>{d.message_id as string}</Mono>],
      ];
    case "sensitive_data_confirmation":
      return [["Choice", yesNo(d.approved, "Show contact details", "Keep them hidden")]];
    case "logout_all":
      return [
        ["Sessions ended", typeof d.sessions_revoked === "number" ? d.sessions_revoked : null],
      ];
    default:
      return [
        ["Reason", text(d.reason)],
        ["By", text(d.by)],
      ];
  }
}

/** Everything one request wrote, oldest first: the story of a turn. */
function SameRequest({ requestId, current }: { requestId: string; current: number }) {
  const events = useRequestEvents(requestId);
  const ordered = [...(events.data ?? [])].reverse();

  return (
    <Section title="Same request">
      <p className="text-ui text-ink-2">
        Everything request <Mono>{shortId(requestId)}</Mono> wrote, oldest first.{" "}
        <Link to="/admin/audit" search={{ request: requestId }} className={linkClass}>
          Show in the log
        </Link>
      </p>
      {events.isPending ? (
        <SkeletonText lines={3} />
      ) : events.isError ? (
        <Notice tone="trouble" title="Couldn’t load the other events">
          {events.error.message}
        </Notice>
      ) : (
        <ol
          aria-label="Events in this request"
          className="flex flex-col divide-y divide-rule rounded-md border border-rule"
        >
          {ordered.map((item) => {
            const here = item.id === current;
            return (
              <li
                key={item.id}
                className={cx(
                  "grid grid-cols-[5.5rem_minmax(0,1fr)_auto] items-baseline gap-3 px-3 py-2 text-ui",
                  here && "bg-selected",
                )}
              >
                <time dateTime={item.created_at} className="text-label text-ink-3 tabular-nums">
                  {formatTimeOfDay(item.created_at)}
                </time>
                <span className="min-w-0">
                  {here ? (
                    <span className="font-medium">
                      {actionLabel(item.action)}{" "}
                      <span className="text-label font-normal text-ink-3">(this event)</span>
                    </span>
                  ) : (
                    <Link
                      to="/admin/audit"
                      search={{ request: requestId, event: item.id }}
                      className={linkClass}
                    >
                      {actionLabel(item.action)}
                    </Link>
                  )}
                  {eventSummary(item) && (
                    <span
                      className="block truncate text-label text-ink-3"
                      title={eventSummary(item)}
                    >
                      {eventSummary(item)}
                    </span>
                  )}
                </span>
                <EventStatus status={item.status} />
              </li>
            );
          })}
        </ol>
      )}
    </Section>
  );
}

/** One audit event in full: who, what, the rest of its request. */
export function AuditEventDetail({ event }: { event: AuditEvent }) {
  const requestId = requestIdOf(event);
  const kind = resourceKind(event);
  const role = actorRole(event);
  const conversation =
    kind === "Conversation"
      ? event.resource
      : event.action === "tool_call"
        ? text(event.detail.conversation_id)
        : null;

  return (
    <div className="flex flex-col gap-7">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <EventStatus status={event.status} />
        <time dateTime={event.created_at} className="text-ui text-ink-2">
          {formatFullTime(event.created_at)}
        </time>
      </div>

      <Section title="What happened">
        <Facts
          rows={[
            [kind ?? "Resource", event.resource && <Mono>{event.resource}</Mono>],
            ...actionFacts(event),
          ]}
        />
        {conversation && (
          <Link to="/admin/audit" search={{ resource: conversation }} className={linkClass}>
            All events in this conversation
          </Link>
        )}
      </Section>

      <Section title="Who">
        <Facts
          rows={[
            ["User", actorLabel(event)],
            ["Role", role],
            ["User id", event.user_id && <Mono>{event.user_id}</Mono>],
            ["IP address", event.ip_address && <Mono>{event.ip_address}</Mono>],
          ]}
        />
        {event.user_id && (
          <Link to="/admin/audit" search={{ user: event.user_id }} className={linkClass}>
            All events by {actorLabel(event)}
          </Link>
        )}
      </Section>

      {requestId && <SameRequest requestId={requestId} current={event.id} />}

      <Section title="As recorded">
        <Facts
          rows={[
            ["Event id", <Mono key="id">{event.id}</Mono>],
            ["Request id", requestId && <Mono>{requestId}</Mono>],
          ]}
        />
        <details className="group">
          <summary className="cursor-pointer text-ui text-ink-2 select-none hover:text-ink">
            Raw detail
          </summary>
          <div className="mt-2">
            <Json value={event.detail} />
          </div>
        </details>
      </Section>
    </div>
  );
}
