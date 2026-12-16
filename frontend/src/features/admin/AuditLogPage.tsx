import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { RotateCw, ScrollText, X } from "lucide-react";
import type { MouseEvent } from "react";

import {
  Button,
  Dialog,
  DrawerContent,
  EmptyState,
  Field,
  Notice,
  Page,
  PageHeader,
  Select,
  Skeleton,
  Spinner,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tr,
} from "@/ui";

import {
  ACTIONS,
  SINCE,
  sinceLabel,
  STATUS_OPTIONS,
  actionLabel,
  actorLabel,
  actorRole,
  auditSearch,
  eventSummary,
  filtersOf,
  formatEventTime,
  hasFilters,
  shortId,
  statusOf,
  type AuditEvent,
  type AuditSearch,
} from "./audit";
import { AuditEventDetail, EventStatus } from "./AuditEventDetail";
import { useAuditEvents, useAuditUsers } from "./queries";

/** Drop unset keys, so the URL carries only the filters in use. */
function compact(search: AuditSearch): AuditSearch {
  return Object.fromEntries(
    Object.entries(search).filter(([, value]) => value !== undefined),
  ) as AuditSearch;
}

export function AuditLogPage() {
  const search = auditSearch.parse(useRouterState({ select: (state) => state.location.search }));
  const navigate = useNavigate();
  const events = useAuditEvents(filtersOf(search));
  const loaded = events.data?.pages.flat() ?? [];
  const open = search.event === undefined ? undefined : loaded.find((e) => e.id === search.event);

  function update(changes: Partial<AuditSearch>, options: { replace?: boolean } = {}) {
    void navigate({ to: "/admin/audit", search: compact({ ...search, ...changes }), ...options });
  }

  // A filter change starts a new list: close the side panel with it.
  const setFilter = (changes: Partial<AuditSearch>) => update({ ...changes, event: undefined });

  const people = useAuditUsers();
  // A user from a link who isn't in the list (yet) still shows by name.
  const linkedUser =
    search.user && !people.data?.some((person) => person.user_id === search.user)
      ? (loaded.find((event) => event.user_id === search.user)?.username ?? `User ${search.user}`)
      : null;

  return (
    <Page title="Audit log" width="wide">
      <PageHeader
        eyebrow="Admin"
        title="Audit log"
        description="Every sign-in, question, tool call and table read, newest first. Filters stay in the address, so a view can be shared."
        actions={
          <Button
            size="sm"
            icon={
              events.isRefetching && !events.isFetchingNextPage ? (
                <Spinner className="size-4" />
              ) : (
                <RotateCw aria-hidden="true" className="size-4" />
              )
            }
            onClick={() => void events.refetch()}
          >
            Refresh
          </Button>
        }
      />

      <div className="mt-8 flex flex-wrap items-end gap-3" role="group" aria-label="Filters">
        <Field label="Action" className="w-52">
          <Select
            value={search.action ?? ""}
            onChange={(event) => setFilter({ action: event.target.value || undefined })}
          >
            <option value="">All actions</option>
            {search.action && !(search.action in ACTIONS) && (
              <option value={search.action}>{search.action}</option>
            )}
            {Object.entries(ACTIONS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Status" className="w-36">
          <Select
            value={search.status ?? ""}
            onChange={(event) => setFilter({ status: event.target.value || undefined })}
          >
            <option value="">Any status</option>
            {STATUS_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {statusOf(value).label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Time" className="w-40">
          <Select
            value={search.since ?? ""}
            onChange={(event) => setFilter({ since: event.target.value || undefined })}
          >
            <option value="">Any time</option>
            {Object.entries(SINCE).map(([value, { label }]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
            {/* A start day, from a Usage link. */}
            {search.since && !Object.hasOwn(SINCE, search.since) && (
              <option value={search.since}>{sinceLabel(search.since)}</option>
            )}
          </Select>
        </Field>

        <Field label="User" className="w-52">
          <Select
            value={search.user ?? ""}
            onChange={(event) => setFilter({ user: event.target.value || undefined })}
          >
            <option value="">Anyone</option>
            {linkedUser && <option value={search.user}>{linkedUser}</option>}
            {(people.data ?? []).map((person) => (
              <option key={person.user_id} value={person.user_id}>
                {person.username ?? `User ${person.user_id}`}
              </option>
            ))}
          </Select>
        </Field>
        {search.resource && (
          <FilterChip
            label="About"
            value={shortId(search.resource)}
            title={search.resource}
            onRemove={() => setFilter({ resource: undefined })}
          />
        )}
        {search.request && (
          <FilterChip
            label="Request"
            value={shortId(search.request)}
            title={search.request}
            onRemove={() => setFilter({ request: undefined })}
          />
        )}
        {hasFilters(search) && (
          <Button
            variant="ghost"
            size="sm"
            className="mb-0.5"
            onClick={() => void navigate({ to: "/admin/audit" })}
          >
            Clear filters
          </Button>
        )}
      </div>

      <div className="mt-5">
        {events.isPending ? (
          <LoadingTable />
        ) : events.isError && loaded.length === 0 ? (
          <Notice
            tone="trouble"
            title="The audit log didn’t load"
            requestId={events.error.requestId}
            action={
              <Button size="sm" onClick={() => void events.refetch()}>
                Try again
              </Button>
            }
          >
            {events.error.message}
          </Notice>
        ) : loaded.length === 0 ? (
          <EmptyState
            className="rounded-lg border border-dashed border-rule-strong"
            icon={<ScrollText aria-hidden="true" />}
            title={hasFilters(search) ? "No events match these filters" : "No events yet"}
            description={
              hasFilters(search)
                ? "Try a longer time range, or another action or status."
                : "Sign-ins, questions and table reads appear here as they happen."
            }
            action={
              hasFilters(search) && (
                <Button onClick={() => void navigate({ to: "/admin/audit" })}>Clear filters</Button>
              )
            }
          />
        ) : (
          <>
            <EventTable
              events={loaded}
              search={search}
              selected={search.event}
              onOpen={(id) => update({ event: id })}
            />
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-label text-ink-3">
              <p aria-live="polite">
                {loaded.length.toLocaleString()} {loaded.length === 1 ? "event" : "events"}, newest
                first
                {events.hasNextPage ? "" : ". That’s all of them."}
              </p>
              {events.hasNextPage && (
                <Button
                  size="sm"
                  disabled={events.isFetchingNextPage}
                  icon={events.isFetchingNextPage ? <Spinner className="size-4" /> : undefined}
                  onClick={() => void events.fetchNextPage()}
                >
                  Load older events
                </Button>
              )}
            </div>
            {events.isFetchNextPageError && (
              <Notice tone="trouble" className="mt-3" title="Older events didn’t load">
                {events.error?.message}
              </Notice>
            )}
          </>
        )}
      </div>

      <Dialog
        open={search.event !== undefined}
        onOpenChange={(isOpen) => {
          if (!isOpen) update({ event: undefined }, { replace: true });
        }}
      >
        <DrawerContent
          width="lg"
          title={open ? actionLabel(open.action) : "Audit event"}
          description={open ? `${actorLabel(open)} · event ${open.id}` : undefined}
        >
          {open ? (
            <AuditEventDetail event={open} />
          ) : events.isPending ? (
            <Skeleton className="h-40" />
          ) : (
            <Notice tone="attention" title="This event isn’t in the list">
              It isn’t among the events loaded with these filters. Load older events, or clear the
              filters.
            </Notice>
          )}
        </DrawerContent>
      </Dialog>
    </Page>
  );
}

function FilterChip({
  label,
  value,
  title,
  onRemove,
}: {
  label: string;
  value: string;
  title?: string;
  onRemove: () => void;
}) {
  return (
    <span
      className="mb-0.5 inline-flex h-8 items-center gap-1 rounded-full border border-rule bg-surface pr-1 pl-3 text-label"
      title={title}
    >
      <span className="text-ink-3">{label}</span>
      <span className="font-medium text-ink">{value}</span>
      <button
        type="button"
        aria-label={`Remove the ${label.toLowerCase()} filter`}
        onClick={onRemove}
        className="ml-0.5 inline-flex size-6 items-center justify-center rounded-full text-ink-3 hover:bg-sunk hover:text-ink pointer-coarse:size-9"
      >
        <X aria-hidden="true" className="size-3.5" />
      </button>
    </span>
  );
}

function EventTable({
  events,
  search,
  selected,
  onOpen,
}: {
  events: AuditEvent[];
  search: AuditSearch;
  selected: number | undefined;
  onOpen: (id: number) => void;
}) {
  // Rows open with a click anywhere; the action is a real link, for
  // the keyboard and for opening an event in a new tab.
  function openRow(event: MouseEvent<HTMLTableRowElement>, id: number) {
    if ((event.target as HTMLElement).closest("a, button")) return;
    onOpen(id);
  }

  return (
    <Table density="compact" caption="Audit events, newest first">
      <THead>
        <Tr>
          {/* Rows never scroll sideways: below 1280px the details sit
              under the action, and on a phone the time and user too. */}
          <Th className="hidden w-40 sm:table-cell">Time</Th>
          <Th className="hidden w-48 sm:table-cell">User</Th>
          <Th className="xl:w-48">Action</Th>
          <Th className="hidden xl:table-cell">Details</Th>
          <Th className="w-28">Status</Th>
        </Tr>
      </THead>
      <TBody>
        {events.map((event) => {
          const summary = eventSummary(event);
          const role = actorRole(event);
          return (
            <Tr
              key={event.id}
              interactive
              selected={event.id === selected}
              onClick={(click) => openRow(click, event.id)}
            >
              <Td className="hidden whitespace-nowrap text-ink-2 tabular-nums sm:table-cell">
                <time dateTime={event.created_at}>{formatEventTime(event.created_at)}</time>
              </Td>
              <Td className="hidden sm:table-cell">
                <span className="block max-w-48 truncate">{actorLabel(event)}</span>
                {role && <span className="block text-label text-ink-3">{role}</span>}
              </Td>
              <Td className="max-w-0 xl:max-w-none xl:whitespace-nowrap">
                <Link
                  to="/admin/audit"
                  search={compact({ ...search, event: event.id })}
                  className="font-medium text-ink hover:text-brand hover:underline focus-visible:underline"
                >
                  {actionLabel(event.action)}
                </Link>
                {summary && <span className="block truncate text-ink-2 xl:hidden">{summary}</span>}
                <span className="block truncate text-label text-ink-3 sm:hidden">
                  {formatEventTime(event.created_at)} · {actorLabel(event)}
                </span>
              </Td>
              <Td className="hidden max-w-0 text-ink-2 xl:table-cell">
                <span className="block truncate" title={summary || undefined}>
                  {summary || <span className="text-ink-3">—</span>}
                </span>
              </Td>
              <Td className="whitespace-nowrap">
                <EventStatus status={event.status} />
              </Td>
            </Tr>
          );
        })}
      </TBody>
    </Table>
  );
}

function LoadingTable() {
  return (
    <div role="status" className="rounded-lg border border-rule bg-surface">
      <span className="sr-only">Loading the audit log</span>
      {Array.from({ length: 8 }, (_, index) => (
        <div
          key={index}
          className="flex items-center gap-6 border-b border-rule px-3 py-3 last:border-b-0"
        >
          <Skeleton className="h-3.5 w-28" />
          <Skeleton className="h-3.5 w-32" />
          <Skeleton className="h-3.5 w-24" />
          <Skeleton className="h-3.5 flex-1" />
          <Skeleton className="h-3.5 w-16" />
        </div>
      ))}
    </div>
  );
}
