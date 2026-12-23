import { findAgent } from "@/lib/agents";
import { AGENT_LINES, LINES, pickLine } from "@/features/dottie/lines";

import { wentWell } from "./dottie-mood";
import { isSettled, type Turn } from "./turn";

/** How long agents work before she remarks on it. */
const LONG_WAIT_MS = 25_000;

/**
 * Whether a turn is one she never talks beside: people's records (HR),
 * personal contact details, or an answer whose agents are unknown.
 */
function isSensitive(turn: Turn): boolean {
  if (turn.decision !== null || turn.answer?.interrupt?.type === "confirm_sensitive") return true;
  if (turn.lanes.some((lane) => !AGENT_LINES[findAgent(lane.agent)?.id ?? "hr"])) return true;
  // Stored before answers recorded their agents.
  return turn.phase === "done" && !turn.live && turn.strategy === null && !turn.clarifying;
}

/**
 * What Dottie says beside the question box, or null for silence.
 *
 * One sensitive turn silences her for the whole conversation: its
 * answer stays on the screen above her. She also says nothing about
 * refusals, errors and incomplete or unchecked answers (the notices do
 * that, plainly), nor while the person is typing.
 */
export function lineFor({
  thread,
  turn,
  draft,
  blocked = false,
  waitedMs = 0,
}: {
  thread: readonly Turn[];
  /** The turn she is following. */
  turn: Turn | undefined;
  draft: string;
  /** A question was refused, or a choice is waiting. */
  blocked?: boolean;
  /** How long the running turn has taken. */
  waitedMs?: number;
}): string | null {
  if (!turn || blocked || thread.some(isSensitive)) return null;
  const say = (lines: readonly string[]) => pickLine(lines, turn.id + turn.question);

  if (!isSettled(turn)) {
    if (turn.phase === "writing") return say(LINES.writing);
    if (turn.phase !== "working") return say(LINES.planning);
    if (waitedMs >= LONG_WAIT_MS) return say(LINES.stillLooking);
    const working = turn.lanes.filter((lane) => lane.status === "working");
    if (working.length !== 1) return say(LINES.team);
    const agent = findAgent(working[0]!.agent);
    return say((agent && AGENT_LINES[agent.id]) ?? LINES.team);
  }

  if (draft.trim()) return null;
  if (turn.phase === "paused") return say(LINES.clarify);
  return turn.phase === "done" && wentWell(turn) ? say(LINES.done) : null;
}
