import {
  CircleCheck,
  CircleDashed,
  CircleSlash,
  CircleX,
  FileText,
  Hand,
  PenLine,
  ShieldCheck,
} from "lucide-react";
import { useId, type ReactNode } from "react";

import { laneDot } from "@/features/dottie/useErrands";
import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { useNow } from "@/lib/useNow";
import { Spinner } from "@/ui";

import {
  agentLabel,
  documentTitle,
  formatClock,
  formatDuration,
  planLabel,
  sourceNumbersLabel,
  uniqueSources,
} from "./format";
import { elapsedMs, isSettled, laneMs, type Lane, type Turn } from "./turn";

type StepState = "waiting" | "working" | "done" | "failed" | "stopped";

const stepIcons: Record<StepState, ReactNode> = {
  waiting: <CircleDashed aria-hidden="true" className="size-3.5 text-ink-3" />,
  working: <Spinner className="size-3.5 text-brand" />,
  done: <CircleCheck aria-hidden="true" className="size-3.5 text-good" />,
  failed: <CircleX aria-hidden="true" className="size-3.5 text-trouble" />,
  stopped: <CircleSlash aria-hidden="true" className="size-3.5 text-ink-3" />,
};

function laneText(lane: Lane, now: number): string {
  const ms = laneMs(lane, now);
  switch (lane.status) {
    case "waiting":
      return "waiting";
    case "working":
      return ms === null ? "working" : `working · ${formatClock(ms)}`;
    case "done":
      return ms === null ? "done" : `done · ${formatDuration(ms)}`;
    case "failed":
      return ms === null ? "failed" : `failed · ${formatDuration(ms)}`;
    case "stopped":
      return "stopped";
  }
}

function writingState(turn: Turn): StepState {
  switch (turn.phase) {
    case "writing":
      return "working";
    case "done":
    case "paused":
    case "resuming":
      return "done";
    case "stopped":
    case "failed":
      return turn.draft ? "stopped" : "waiting";
    default:
      return "waiting";
  }
}

/** The contact-details step of a live turn that paused for it. */
function contactStep(turn: Turn): { icon: ReactNode; text: string } | null {
  if (turn.phase === "paused" && turn.answer?.interrupt?.type === "confirm_sensitive") {
    return {
      icon: <Hand aria-hidden="true" className="size-3.5 text-attention" />,
      text: "waiting for you",
    };
  }
  if (turn.phase === "resuming") return { icon: stepIcons.working, text: "finishing" };
  if (turn.decision === null) return null;
  return { icon: stepIcons.done, text: turn.decision ? "shown" : "kept hidden" };
}

/**
 * How one answer was made: the plan, each agent's status and time, the
 * writing step, and the documents cited. Fed by the stream while the
 * turn runs; reopened answers show the stored statuses and times.
 */
export function RunTrace({ turn, className }: { turn: Turn; className?: string }) {
  const headingId = useId();
  const running = !isSettled(turn);
  const now = useNow(running);
  const elapsed = elapsedMs(turn, now);
  const sources = uniqueSources(turn.answer?.sources);
  const writing = writingState(turn);
  const showWriting = turn.live || turn.lanes.length > 0;
  const contacts = contactStep(turn);

  return (
    <section aria-labelledby={headingId} className={cx("text-ui", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <h3 id={headingId} className="text-label font-semibold text-ink">
          Run trace
        </h3>
        {elapsed !== null && (
          <p className="text-label text-ink-3 tabular-nums">
            {running ? (
              <>
                <span className="font-mono text-ink-2">{formatClock(elapsed)}</span> elapsed
              </>
            ) : (
              <>took {formatDuration(elapsed)}</>
            )}
          </p>
        )}
      </div>
      <p className="mt-0.5 text-label text-ink-3">{planLabel(turn)}</p>

      {(turn.lanes.length > 0 || showWriting) && (
        <ol className="mt-3 flex flex-col">
          {turn.lanes.map((lane) => (
            <li key={lane.agent} className="border-t border-rule py-2 first:border-t-0">
              <div className="flex items-center gap-2">
                <span
                  {...laneDot(turn.id, lane.agent)}
                  aria-hidden="true"
                  className={cx(
                    "size-2 shrink-0 rounded-full",
                    findAgent(lane.agent)?.dotClass ?? "bg-ink-3",
                  )}
                />
                <span className="flex-1 font-medium text-ink">{agentLabel(lane.agent)}</span>
                {stepIcons[lane.status]}
                <span className="text-label text-ink-2 tabular-nums">{laneText(lane, now)}</span>
              </div>
              {lane.error && <p className="mt-1 pl-4 text-label text-trouble">{lane.error}</p>}
            </li>
          ))}
          {showWriting && (
            <li className="border-t border-rule py-2 first:border-t-0">
              <div className="flex items-center gap-2">
                <PenLine aria-hidden="true" className="size-3.5 shrink-0 text-ink-3" />
                <span className="flex-1 font-medium text-ink">Writing answer</span>
                {writing === "working" ? (
                  <span className="rounded-sm bg-signal px-1.5 text-label font-medium text-signal-ink">
                    streaming
                  </span>
                ) : (
                  <>
                    {stepIcons[writing]}
                    <span className="text-label text-ink-2">{writing}</span>
                  </>
                )}
              </div>
            </li>
          )}
          {contacts && (
            <li className="border-t border-rule py-2">
              <div className="flex items-center gap-2">
                <ShieldCheck aria-hidden="true" className="size-3.5 shrink-0 text-ink-3" />
                <span className="flex-1 font-medium text-ink">Contact details</span>
                {contacts.icon}
                <span className="text-label text-ink-2">{contacts.text}</span>
              </div>
            </li>
          )}
        </ol>
      )}

      {(isSettled(turn) || sources.length > 0) && turn.phase !== "unanswered" && (
        <div className="mt-4">
          <h4 className="text-label font-semibold text-ink">Sources</h4>
          {sources.length > 0 ? (
            <ul className="mt-1.5 flex flex-col gap-1.5">
              {sources.map((source) => (
                <li
                  key={`${source.source_path ?? source.document_name}#${source.page_number ?? ""}`}
                  className="flex items-start gap-2 text-label text-ink-2"
                >
                  <FileText aria-hidden="true" className="mt-0.5 size-3.5 shrink-0 text-ink-3" />
                  <span>
                    {documentTitle(source)}
                    {source.page_number != null && (
                      <span className="text-ink-3"> · page {source.page_number}</span>
                    )}
                    {source.passages.length > 0 && (
                      <span className="text-ink-3 tabular-nums">
                        {" "}
                        · {sourceNumbersLabel(source.passages)}
                      </span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-label text-ink-3">
              {turn.lanes.some((lane) => lane.agent === "knowledge")
                ? "No document pages were cited."
                : turn.lanes.length > 0
                  ? "No documents used. Figures come from the ERP data agents."
                  : "No documents used."}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
