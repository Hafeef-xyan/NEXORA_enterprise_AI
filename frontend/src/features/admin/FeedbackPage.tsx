import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { MessageSquareText, ThumbsDown, ThumbsUp } from "lucide-react";
import type { MouseEvent, ReactNode } from "react";
import { z } from "zod";

import { CopyAnswer } from "@/features/assistant/CopyAnswer";
import { agentLabel, formatDuration } from "@/features/assistant/format";
import { Markdown } from "@/features/assistant/Markdown";
import { roleLabel } from "@/features/auth/permissions";
import { cx } from "@/lib/cx";
import {
  AgentBadge,
  Badge,
  Button,
  Dialog,
  DrawerContent,
  EmptyState,
  Notice,
  Page,
  PageHeader,
  SegmentedControl,
  Skeleton,
  SkeletonText,
  Spinner,
} from "@/ui";

import { formatEventTime, formatFullTime } from "./audit";
import { EventStatus } from "./AuditEventDetail";
import { evalEntry, plainText } from "./feedback";
import {
  useFeedback,
  useRatedTurn,
  useRaters,
  type FeedbackEntry,
  type FeedbackRating,
  type Rater,
} from "./queries";

const RATINGS = ["down", "up", "all"] as const;
type RatingView = (typeof RATINGS)[number];

/** The page's query string: which ratings, and the one open. */
const feedbackSearch = z.object({
  rating: z.enum(RATINGS).optional().catch(undefined),
  entry: z.coerce.number().int().positive().optional().catch(undefined),
});
type FeedbackSearch = z.infer<typeof feedbackSearch>;

const linkClass =
  "text-ui font-medium text-brand underline-offset-2 hover:underline focus-visible:underline";

function raterName(entry: FeedbackEntry, raters: Map<string, Rater> | undefined) {
  const rater = raters?.get(entry.user_id);
  return {
    name: rater?.username ?? `User ${entry.user_id}`,
    role: rater?.role ? roleLabel(rater.role) : null,
  };
}

function RatingBadge({ rating }: { rating: string }) {
  return rating === "down" ? (
    <Badge tone="attention" icon={<ThumbsDown aria-hidden="true" className="size-3.5" />}>
      Not helpful
    </Badge>
  ) : (
    <Badge tone="good" icon={<ThumbsUp aria-hidden="true" className="size-3.5" />}>
      Helpful
    </Badge>
  );
}

export function FeedbackPage() {
  const search = feedbackSearch.parse(useRouterState({ select: (state) => state.location.search }));
  const navigate = useNavigate();
  const view: RatingView = search.rating ?? "down";
  const rating: FeedbackRating | undefined = view === "all" ? undefined : view;
  const feedback = useFeedback(rating);
  const raters = useRaters();
  const entries = feedback.data?.pages.flat() ?? [];
  const open = search.entry === undefined ? undefined : entries.find((e) => e.id === search.entry);

  function update(changes: Partial<FeedbackSearch>, replace = false) {
    const next = { ...search, ...changes };
    void navigate({
      to: "/admin/feedback",
      search: {
        ...(next.rating && next.rating !== "down" ? { rating: next.rating } : {}),
        ...(next.entry ? { entry: next.entry } : {}),
      },
      replace,
    });
  }

  return (
    <Page title="Feedback" width="wide">
      <PageHeader
        eyebrow="Admin"
        title="Feedback"
        description="Answers people rated. Not-helpful answers come first: they are candidates for the eval datasets."
      />

      <div className="mt-8">
        <SegmentedControl
          label="Ratings shown"
          value={view}
          onChange={(value) => update({ rating: value, entry: undefined })}
          options={[
            { value: "down", label: "Not helpful" },
            { value: "up", label: "Helpful" },
            { value: "all", label: "All" },
          ]}
        />
      </div>

      <div className="mt-5">
        {feedback.isPending ? (
          <div role="status" className="flex flex-col gap-3">
            <span className="sr-only">Loading feedback</span>
            {Array.from({ length: 3 }, (_, index) => (
              <Skeleton key={index} className="h-28" />
            ))}
          </div>
        ) : feedback.isError && entries.length === 0 ? (
          <Notice
            tone="trouble"
            title="Feedback didn’t load"
            requestId={feedback.error.requestId}
            action={
              <Button size="sm" onClick={() => void feedback.refetch()}>
                Try again
              </Button>
            }
          >
            {feedback.error.message}
          </Notice>
        ) : entries.length === 0 ? (
          <EmptyState
            className="rounded-lg border border-dashed border-rule-strong"
            icon={<MessageSquareText aria-hidden="true" />}
            title={
              view === "down"
                ? "No answers marked not helpful"
                : view === "up"
                  ? "No answers marked helpful"
                  : "No answers rated yet"
            }
            description="People rate answers with the thumbs under each one in the assistant. Ratings appear here with any comment."
          />
        ) : (
          <>
            <ul
              aria-label="Ratings"
              className={cx("flex flex-col gap-3", feedback.isPlaceholderData && "opacity-60")}
            >
              {entries.map((entry) => (
                <FeedbackRow
                  key={entry.id}
                  entry={entry}
                  rater={raterName(entry, raters.data)}
                  view={view}
                  selected={entry.id === search.entry}
                  onOpen={() => update({ entry: entry.id })}
                />
              ))}
            </ul>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-label text-ink-3">
              <p>
                {entries.length} {entries.length === 1 ? "rating" : "ratings"}, newest first
              </p>
              {feedback.hasNextPage && (
                <Button
                  size="sm"
                  disabled={feedback.isFetchingNextPage}
                  icon={feedback.isFetchingNextPage ? <Spinner className="size-4" /> : undefined}
                  onClick={() => void feedback.fetchNextPage()}
                >
                  Load older ratings
                </Button>
              )}
            </div>
          </>
        )}
      </div>

      <Dialog
        open={search.entry !== undefined}
        onOpenChange={(isOpen) => {
          if (!isOpen) update({ entry: undefined }, true);
        }}
      >
        <DrawerContent
          width="lg"
          title={open ? (open.rating === "down" ? "Not helpful" : "Helpful") : "Rating"}
          description={
            open
              ? `Rated by ${raterName(open, raters.data).name} · ${formatFullTime(open.created_at)}`
              : undefined
          }
        >
          {open ? (
            <FeedbackDetail entry={open} />
          ) : feedback.isPending ? (
            <SkeletonText lines={6} />
          ) : (
            <Notice tone="attention" title="This rating isn’t in the list">
              It isn’t among the ratings loaded here. Choose All, or load older ratings.
            </Notice>
          )}
        </DrawerContent>
      </Dialog>
    </Page>
  );
}

function FeedbackRow({
  entry,
  rater,
  view,
  selected,
  onOpen,
}: {
  entry: FeedbackEntry;
  rater: { name: string; role: string | null };
  view: RatingView;
  selected: boolean;
  onOpen: () => void;
}) {
  function open(event: MouseEvent<HTMLElement>) {
    if ((event.target as HTMLElement).closest("a, button")) return;
    onOpen();
  }

  return (
    <li
      onClick={open}
      className={cx(
        "grid cursor-pointer gap-x-8 gap-y-3 rounded-lg border bg-surface px-4 py-4 transition-colors duration-150 hover:border-rule-strong",
        "md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]",
        selected ? "border-brand" : "border-rule",
      )}
    >
      <div className="min-w-0">
        <Link
          to="/admin/feedback"
          search={{ ...(view === "down" ? {} : { rating: view }), entry: entry.id }}
          className="text-ui font-semibold text-ink hover:text-brand hover:underline focus-visible:underline"
        >
          {entry.question}
        </Link>
        <p className="mt-1.5 line-clamp-3 text-ui text-ink-2">{plainText(entry.answer)}</p>
      </div>
      <div className="flex min-w-0 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <RatingBadge rating={entry.rating} />
          <span className="text-label text-ink-3">
            {rater.name}
            {rater.role && ` · ${rater.role}`} ·{" "}
            <time dateTime={entry.created_at}>{formatEventTime(entry.created_at)}</time>
          </span>
        </div>
        {entry.comment ? (
          <blockquote className="border-l-2 border-rule-strong pl-3 text-ui text-ink">
            {entry.comment}
          </blockquote>
        ) : (
          <p className="text-ui text-ink-3">No comment</p>
        )}
      </div>
    </li>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-label font-semibold tracking-wide text-ink-3 uppercase">{title}</h3>
      {children}
    </section>
  );
}

function FeedbackDetail({ entry }: { entry: FeedbackEntry }) {
  const turn = useRatedTurn(entry);
  const agents = Array.isArray(turn.data?.detail.agents)
    ? (turn.data.detail.agents as unknown[]).filter((a): a is string => typeof a === "string")
    : [];
  const duration = turn.data?.detail.duration_ms;

  return (
    <div className="flex flex-col gap-7">
      <Section title="Question">
        <p className="text-body font-medium text-ink">{entry.question}</p>
      </Section>

      <Section title="Answer">
        <Markdown className="rounded-md border border-rule px-4 py-3">{entry.answer}</Markdown>
      </Section>

      <Section title="Comment">
        {entry.comment ? (
          <blockquote className="border-l-2 border-rule-strong pl-3 text-body text-ink">
            {entry.comment}
          </blockquote>
        ) : (
          <p className="text-ui text-ink-3">No comment.</p>
        )}
      </Section>

      <Section title="The turn">
        {turn.isPending ? (
          <SkeletonText lines={2} />
        ) : turn.isError ? (
          <Notice tone="trouble" title="Couldn’t look up the turn">
            {turn.error.message}
          </Notice>
        ) : turn.data ? (
          <>
            <div className="flex flex-wrap items-center gap-2">
              {agents.map((agent) => (
                <AgentBadge key={agent} agent={agent}>
                  {agentLabel(agent)}
                </AgentBadge>
              ))}
              <EventStatus status={turn.data.status} />
              {typeof duration === "number" && (
                <span className="text-label text-ink-3">took {formatDuration(duration)}</span>
              )}
            </div>
            <Link
              to="/admin/audit"
              search={{ resource: entry.conversation_id, event: turn.data.id }}
              className={linkClass}
            >
              Open this turn in the audit log
            </Link>
          </>
        ) : (
          <p className="text-ui text-ink-2">
            The audit log has no chat event for this question in this conversation.{" "}
            <Link
              to="/admin/audit"
              search={{ resource: entry.conversation_id }}
              className={linkClass}
            >
              See the conversation’s events
            </Link>
          </p>
        )}
      </Section>

      <Section title="For the eval set">
        <p className="text-ui text-ink-2">
          A draft entry for <code className="font-mono text-caption">routing_eval.json</code>, with
          the agents that answered. Check they are the right ones before adding it.
        </p>
        <pre className="overflow-auto rounded-md bg-sunk px-3 py-2 font-mono text-caption whitespace-pre-wrap break-all text-ink-2">
          {evalEntry(entry, agents)}
        </pre>
        <div>
          <CopyAnswer text={evalEntry(entry, agents)} label="Copy as eval entry" />
        </div>
      </Section>

      <Section title="Ids">
        <dl className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-x-4 gap-y-2 text-ui">
          <dt className="text-ink-3">Conversation</dt>
          <dd className="font-mono text-caption break-all">{entry.conversation_id}</dd>
          <dt className="text-ink-3">Message</dt>
          <dd className="font-mono text-caption break-all">{entry.message_id}</dd>
          <dt className="text-ink-3">Rating</dt>
          <dd className="font-mono text-caption">{entry.id}</dd>
          {entry.versions && (
            <>
              {entry.versions.app && (
                <>
                  <dt className="text-ink-3">NEXORA</dt>
                  <dd className="font-mono text-caption">{entry.versions.app}</dd>
                </>
              )}
              <dt className="text-ink-3">Prompt set</dt>
              <dd className="font-mono text-caption">{entry.versions.prompts}</dd>
              <dt className="text-ink-3">Models chosen</dt>
              <dd className="font-mono text-caption break-all">
                {[...new Set(Object.values(entry.versions.models))].join(", ")}
              </dd>
              {entry.versions.used && (
                <>
                  <dt className="text-ink-3">Models that replied</dt>
                  <dd className="font-mono text-caption break-all">
                    {Object.keys(entry.versions.used).length === 0
                      ? "None"
                      : Object.entries(entry.versions.used).map(([role, models]) => (
                          <span key={role} className="block">
                            {role}: {models.join(", then ")}
                          </span>
                        ))}
                  </dd>
                </>
              )}
            </>
          )}
        </dl>
        {entry.trace_url && (
          <a href={entry.trace_url} target="_blank" rel="noreferrer" className={linkClass}>
            Open the trace in Langfuse
          </a>
        )}
      </Section>
    </div>
  );
}
