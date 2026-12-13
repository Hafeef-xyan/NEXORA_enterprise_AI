import { Check, ChevronDown, Copy } from "lucide-react";
import { useEffect, useId, useState } from "react";

import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { useNow } from "@/lib/useNow";
import { Button, Notice } from "@/ui";

import { Feedback } from "./Feedback";
import { agentLabel, askedTime, formatClock, formatDuration, listJoin } from "./format";
import { Markdown } from "./Markdown";
import { RunTrace } from "./RunTrace";
import { elapsedMs, isSettled, type Turn } from "./turn";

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
    case "stopped":
      return "Stopped";
    case "failed":
      return "The question wasn’t answered";
    case "unanswered":
      return "";
  }
}

function CopyAnswer({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);

  return (
    <Button
      size="sm"
      variant="ghost"
      icon={
        copied ? (
          <Check aria-hidden="true" className="size-4" />
        ) : (
          <Copy aria-hidden="true" className="size-4" />
        )
      }
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
        } catch {
          // Clipboard refused: the text can still be selected by hand.
        }
      }}
    >
      {copied ? "Copied" : "Copy"}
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
}

/** One question and its answer, set as a short document. */
export function TurnView({ turn, selected, onSelect, sidePanel }: TurnViewProps) {
  const questionId = useId();
  const traceId = useId();
  const [traceOpen, setTraceOpen] = useState(false);
  const running = !isSettled(turn);
  const now = useNow(running);
  const time = askedTime(turn);
  const answer = turn.answer;
  const elapsed = elapsedMs(turn, now);
  const hasTrace = turn.live || turn.strategy !== null;
  const failedAgents = Object.entries(answer?.errors ?? {});
  const text =
    turn.phase === "done" || turn.phase === "paused" ? (answer?.answer ?? "") : turn.draft;

  return (
    <article aria-labelledby={questionId} className="scroll-mt-20">
      <header>
        <h2 id={questionId} className="text-title font-semibold text-ink [overflow-wrap:anywhere]">
          {turn.question}
        </h2>
        <p className="mt-1 text-label text-ink-3">{time ? `You · ${time}` : "You"}</p>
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
                ? "border-brand bg-brand-soft text-ink"
                : "border-rule bg-surface",
            )}
          >
            <span className="flex -space-x-0.5" aria-hidden="true">
              {turn.lanes.map((lane) => (
                <span
                  key={lane.agent}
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

      {running && (
        <p aria-live="polite" className="sr-only">
          {progressText(turn)}
        </p>
      )}

      <div className="mt-4">
        {text ? (
          <div className={cx(turn.phase === "stopped" && "opacity-70")}>
            <Markdown>{text}</Markdown>
            {turn.phase === "writing" && (
              <span
                aria-hidden="true"
                className="ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 animate-pulse-soft rounded-xs bg-brand"
              />
            )}
          </div>
        ) : running ? (
          <p className="flex items-center gap-2 text-ui text-ink-3">
            <span
              aria-hidden="true"
              className="size-1.5 animate-pulse-soft rounded-full bg-brand"
            />
            {progressText(turn)}…
          </p>
        ) : null}
      </div>

      <div className="mt-4 flex flex-col gap-3 empty:hidden">
        {turn.phase === "paused" && answer?.interrupt && (
          <Notice tone="info" title={answer.interrupt.message}>
            Reply below to continue.
          </Notice>
        )}

        {turn.phase === "done" && failedAgents.length > 0 && (
          <Notice tone="attention" title="Part of this answer may be missing">
            <ul className="flex flex-col gap-0.5">
              {failedAgents.map(([agent, message]) => (
                <li key={agent}>
                  {agentLabel(agent)}: {message}
                </li>
              ))}
            </ul>
          </Notice>
        )}

        {turn.phase === "failed" && turn.error && (
          <Notice
            tone="trouble"
            title="This question wasn’t answered"
            requestId={turn.error.requestId}
          >
            {turn.error.message}
          </Notice>
        )}

        {turn.phase === "stopped" && (
          <p className="text-ui text-ink-3">
            {turn.draft
              ? "Stopped before the answer was finished."
              : "Stopped before an answer was written."}
          </p>
        )}

        {turn.phase === "unanswered" && (
          <p className="text-ui text-ink-3">No answer was saved for this question.</p>
        )}
      </div>

      {turn.phase === "done" && answer?.message_id && turn.conversationId && (
        <footer className="mt-4 flex flex-wrap items-start gap-x-3 gap-y-2">
          <CopyAnswer text={answer.answer} />
          <Feedback conversationId={turn.conversationId} messageId={answer.message_id} />
        </footer>
      )}
    </article>
  );
}
