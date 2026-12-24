import { ChevronDown, RotateCcw } from "lucide-react";
import { useId, useRef, useState } from "react";

import { laneDot } from "@/features/dottie/useErrands";
import { ReadAloud } from "@/features/voice/ReadAloud";
import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { useNow } from "@/lib/useNow";
import { Button, Notice } from "@/ui";

import { CopyAnswer } from "./CopyAnswer";
import { Feedback } from "./Feedback";
import { agentLabel, askedTime, formatClock, formatDuration, listJoin } from "./format";
import { ClarificationCard, ConfirmContactsCard } from "./Interrupts";
import { Markdown } from "./Markdown";
import { GroundingNote } from "./Grounding";
import { RunTrace } from "./RunTrace";
import { elapsedMs, isSettled, isSmallTalk, type Turn } from "./turn";

export type Interrupt = NonNullable<NonNullable<Turn["answer"]>["interrupt"]>;

/** What the turn is doing, in words: shown while it runs and announced
 * to screen readers (once per change, not per token). */
function progressText(turn: Turn): string {
  const working = turn.lanes
    .filter((lane) => lane.status === "working")
    .map((lane) => agentLabel(lane.agent));
  switch (turn.phase) {
    case "sending":
    case "planning":
      return "Choosing the agents for your question";
    case "working":
      return working.length > 0
        ? `${listJoin(working)} ${working.length === 1 ? "is" : "are"} working`
        : "Agents are working";
    case "writing":
      return "Writing the answer";
    case "done":
      return "Answer ready";
    case "paused":
      return "Waiting for your reply";
    case "resuming":
      return turn.decision
        ? "Showing the contact details"
        : "Finishing without the contact details";
    case "stopped":
      return "Stopped";
    case "failed":
      return "The question wasn’t answered";
    case "unanswered":
      return "";
  }
}

/** Why a question that reached the server got no answer. */
function failureTitle(turn: Turn): string {
  const message = turn.error?.message ?? "";
  if (/did not finish within/i.test(message)) return "NEXORA took too long to answer";
  if (turn.error?.code === "network_error") return "The connection was lost";
  return "This question wasn’t answered";
}

function AskAgain({
  onRetry,
  variant = "secondary",
}: {
  onRetry: () => void;
  variant?: "secondary" | "ghost";
}) {
  return (
    <Button
      size="sm"
      variant={variant}
      onClick={onRetry}
      icon={<RotateCcw aria-hidden="true" className="size-3.5" />}
    >
      Ask again
    </Button>
  );
}

interface TurnViewProps {
  turn: Turn;
  /** Wide screens show the trace beside the thread; this turn is the one shown there. */
  selected: boolean;
  /** Wide screens: show this turn's trace in the side panel. */
  onSelect: () => void;
  /** True when the side panel exists (wide screens). */
  sidePanel: boolean;
  /** The last turn of the thread: only it can still be waiting on the person. */
  latest?: boolean;
  /** The previous turn asked for a detail: this question is the reply. */
  isReply?: boolean;
  /** A stored question the server says is still waiting (a 409 on the
   * next message), when this tab did not see it pause. */
  awaiting?: Interrupt | null;
  /** Send the same question again, as a new turn. */
  onRetry?: () => void;
  /** Answer a contact-details pause. */
  onDecide?: (approve: boolean) => void;
  /** Put the cursor in the composer, to answer a clarification. */
  onReply?: () => void;
}

/** One question and its answer, set as a short document. */
export function TurnView({
  turn,
  selected,
  onSelect,
  sidePanel,
  latest = false,
  isReply = false,
  awaiting = null,
  onRetry,
  onDecide,
  onReply,
}: TurnViewProps) {
  const questionId = useId();
  const traceId = useId();
  const answerRef = useRef<HTMLDivElement | null>(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const running = !isSettled(turn);
  const now = useNow(running);
  const time = askedTime(turn);
  const answer = turn.answer;
  const elapsed = elapsedMs(turn, now);
  const pausedHere = turn.phase === "paused" || turn.phase === "resuming";
  const interrupt = pausedHere ? (answer?.interrupt ?? null) : latest ? awaiting : null;
  // Waiting for a reply, or a reopened question the person answered.
  const clarification =
    interrupt?.type === "clarification" || (Boolean(turn.clarifying) && !interrupt);
  const confirming = interrupt?.type === "confirm_sensitive";
  const smallTalk = isSmallTalk(turn);
  // Small talk and a clarifying question have no agents to trace.
  const hasTrace =
    (turn.live || turn.strategy !== null) &&
    !smallTalk &&
    !(clarification && turn.lanes.length === 0);
  const failedAgents = Object.entries(answer?.errors ?? {});
  const doneAgents = turn.lanes
    .filter((lane) => lane.status === "done")
    .map((lane) => agentLabel(lane.agent));
  const text = clarification
    ? ""
    : turn.phase === "done" || pausedHere
      ? (answer?.answer ?? "")
      : turn.draft;

  return (
    <article aria-labelledby={questionId} className="scroll-mt-20">
      <header>
        <h2 id={questionId} className="text-title font-semibold text-ink [overflow-wrap:anywhere]">
          {turn.question}
        </h2>
        <p className="mt-1 text-label text-ink-3">
          {isReply ? "Your reply" : "You"}
          {time && ` · ${time}`}
        </p>
      </header>

      {hasTrace && (
        <div className="mt-3">
          <button
            type="button"
            onClick={() => (sidePanel ? onSelect() : setTraceOpen((open) => !open))}
            aria-expanded={sidePanel ? undefined : traceOpen}
            aria-controls={sidePanel ? undefined : traceId}
            aria-pressed={sidePanel ? selected : undefined}
            className={cx(
              "inline-flex h-7 max-w-full items-center gap-2 rounded-full border px-2.5 text-label text-ink-2 transition-colors hover:border-rule-strong hover:text-ink pointer-coarse:h-11",
              sidePanel && selected
                ? "border-brand bg-selected text-ink"
                : "border-rule bg-surface",
            )}
          >
            <span className="flex -space-x-0.5" aria-hidden="true">
              {turn.lanes.map((lane) => (
                <span
                  key={lane.agent}
                  {...laneDot(turn.id, lane.agent)}
                  className={cx(
                    "size-2 rounded-full ring-2 ring-surface",
                    findAgent(lane.agent)?.dotClass ?? "bg-ink-3",
                  )}
                />
              ))}
            </span>
            <span className="truncate">
              {turn.lanes.length > 0
                ? listJoin(turn.lanes.map((lane) => agentLabel(lane.agent)))
                : "Run trace"}
              {elapsed !== null && (
                <>
                  {" · "}
                  <span className="tabular-nums">
                    {running ? formatClock(elapsed) : formatDuration(elapsed)}
                  </span>
                </>
              )}
            </span>
            {!sidePanel && (
              <ChevronDown
                aria-hidden="true"
                className={cx("size-3.5 shrink-0 transition-transform", traceOpen && "rotate-180")}
              />
            )}
            <span className="sr-only">{sidePanel ? ", show run trace" : ", run trace"}</span>
          </button>
          {!sidePanel && traceOpen && (
            <div id={traceId} className="mt-3 rounded-md border border-rule bg-surface p-3.5">
              <RunTrace turn={turn} />
            </div>
          )}
        </div>
      )}

      {turn.live && (
        <p aria-live="polite" className="sr-only">
          {progressText(turn)}
        </p>
      )}

      <div className="mt-4">
        {text ? (
          <div
            ref={answerRef}
            className={cx(
              "transition-opacity",
              (turn.phase === "stopped" || turn.phase === "resuming") && "opacity-60",
            )}
          >
            <Markdown>{text}</Markdown>
            {turn.phase === "writing" && (
              <span
                aria-hidden="true"
                className="ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 animate-pulse-soft rounded-xs bg-brand"
              />
            )}
          </div>
        ) : null}
        {running && (!text || turn.phase === "resuming") && (
          <p className={cx("flex items-center gap-2 text-ui text-ink-3", text && "mt-3")}>
            <span
              aria-hidden="true"
              className="size-1.5 animate-pulse-soft rounded-full bg-brand"
            />
            {progressText(turn)}…
          </p>
        )}
      </div>

      <div className="mt-4 flex flex-col gap-3 empty:hidden">
        {clarification && (
          <ClarificationCard
            question={answer?.answer || interrupt?.message || ""}
            waiting={latest && interrupt !== null}
            onReply={onReply}
          />
        )}

        {confirming && latest && onDecide && (
          <ConfirmContactsCard
            hasPreview={Boolean(text)}
            decision={turn.decision}
            busy={turn.phase === "resuming"}
            error={turn.error?.message ?? null}
            onDecide={onDecide}
          />
        )}

        {turn.phase === "done" && turn.decision !== null && (
          <p className="text-label text-ink-3">
            {turn.decision
              ? "Contact details shown at your request."
              : "Contact details kept hidden, as you chose."}
          </p>
        )}

        {turn.phase === "done" && !clarification && answer?.grounding && (
          <GroundingNote grounding={answer.grounding} />
        )}

        {turn.phase === "done" && failedAgents.length > 0 && (
          <Notice
            tone="attention"
            title="Part of this answer is missing"
            action={onRetry && <AskAgain onRetry={onRetry} />}
          >
            <ul className="flex flex-col gap-0.5">
              {failedAgents.map(([agent, message]) => (
                <li key={agent}>
                  {agentLabel(agent)} didn’t finish: {message}
                </li>
              ))}
            </ul>
            {doneAgents.length > 0 && (
              <p className="mt-1">
                The {listJoin(doneAgents)} {doneAgents.length === 1 ? "part is" : "parts are"}{" "}
                complete.
              </p>
            )}
          </Notice>
        )}

        {turn.phase === "failed" && turn.error && (
          <Notice
            tone="trouble"
            title={failureTitle(turn)}
            requestId={turn.error.requestId}
            action={onRetry && <AskAgain onRetry={onRetry} />}
          >
            {turn.error.message}
          </Notice>
        )}

        {turn.phase === "stopped" && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <p className="text-ui text-ink-3">
              {turn.draft
                ? "Stopped before the answer was finished."
                : "Stopped before an answer was written."}
            </p>
            {onRetry && <AskAgain onRetry={onRetry} variant="ghost" />}
          </div>
        )}

        {turn.phase === "unanswered" && !interrupt && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <p className="text-ui text-ink-3">No answer was saved for this question.</p>
            {latest && onRetry && <AskAgain onRetry={onRetry} variant="ghost" />}
          </div>
        )}
      </div>

      {turn.phase === "done" &&
        !clarification &&
        !smallTalk &&
        answer?.message_id &&
        turn.conversationId && (
          <footer className="mt-4 flex flex-wrap items-start gap-x-3 gap-y-2">
            <CopyAnswer text={answer.answer} />
            <ReadAloud
              id={answer.message_id}
              answer={answerRef}
              sensitive={turn.decision === true || turn.lanes.some((lane) => lane.agent === "hr")}
            />
            <Feedback
              conversationId={turn.conversationId}
              messageId={answer.message_id}
              stored={turn.feedback?.rating ?? null}
            />
          </footer>
        )}
    </article>
  );
}
