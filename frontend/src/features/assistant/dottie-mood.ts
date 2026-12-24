import { isWaitError, type ApiError } from "@/lib/api/errors";
import { findAgent, type AgentId } from "@/lib/agents";
import type { DottieMood } from "@/ui/dottie";

import { isSettled, isSmallTalk, type Turn } from "./turn";

interface Scene {
  /** The newest turn, if any. */
  turn: Turn | undefined;
  /** What is typed in the question box. */
  draft: string;
  /** Why the last question was refused, while it is shown. */
  notice?: ApiError | null;
  waitSeconds?: number;
  /** A stored answer waits on a contact-details choice. */
  awaitingChoice?: boolean;
  /** An answer is being read aloud. */
  speaking?: boolean;
  /** The microphone is on. */
  hearing?: boolean;
}

/** An answer worth celebrating: complete, checked, from real records,
 * and not about people's pay, attendance or employment. */
export function wentWell(turn: Turn): boolean {
  const { answer, lanes } = turn;
  return (
    turn.live &&
    lanes.length > 0 &&
    !lanes.some((lane) => lane.agent === "hr") &&
    Object.keys(answer?.errors ?? {}).length === 0 &&
    answer?.grounding?.grounded !== false
  );
}

/**
 * Dottie's mood for what the assistant is doing. The screen always says
 * the same in words (TurnView, ComposerNotice); this only acts it out.
 */
export function moodFor({
  turn,
  draft,
  notice = null,
  waitSeconds = 0,
  awaitingChoice = false,
  speaking = false,
  hearing = false,
}: Scene): DottieMood {
  if (turn && !isSettled(turn)) {
    switch (turn.phase) {
      case "sending":
        return "listening";
      case "planning":
        return "thinking";
      case "working":
        return "working";
      default:
        return "writing"; // writing, or finishing after a choice
    }
  }

  if (hearing) return "listening";
  if (awaitingChoice || turn?.answer?.interrupt?.type === "confirm_sensitive") {
    if (awaitingChoice || turn?.phase === "paused") return "discreet";
  }
  // ComposerNotice clears itself when a wait is over; so does she.
  if (notice && !(isWaitError(notice) && waitSeconds <= 0)) return "sorry";
  if (speaking) return "speaking";
  if (draft.trim()) return "listening";
  if (!turn) return "hello";

  switch (turn.phase) {
    case "paused":
      return "curious";
    case "failed":
      return "sorry";
    case "done":
      if (isSmallTalk(turn)) return turn.live ? "hello" : "listening";
      if (turn.strategy === "denied") return turn.live ? "firm" : "listening";
      return wentWell(turn) ? "delighted" : "listening";
    default:
      return "listening";
  }
}

/** The agents running right now, for her dots. */
export function runningAgents(turn: Turn | undefined): AgentId[] {
  if (turn?.phase !== "working") return [];
  return turn.lanes
    .filter((lane) => lane.status === "working")
    .flatMap((lane) => findAgent(lane.agent)?.id ?? []);
}
