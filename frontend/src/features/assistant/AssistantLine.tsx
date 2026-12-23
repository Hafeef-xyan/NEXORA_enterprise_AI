import { DottieBubble } from "@/features/dottie/DottieSpots";
import { useNow } from "@/lib/useNow";

import { lineFor } from "./dottie-line";
import { elapsedMs, isSettled, type Turn } from "./turn";

/** Dottie's line for the conversation. Its own component, so the
 * running clock redraws only this. */
export function AssistantLine({
  thread,
  turn,
  draft,
  blocked,
}: {
  thread: readonly Turn[] | undefined;
  turn: Turn | undefined;
  draft: string;
  blocked: boolean;
}) {
  const running = turn !== undefined && !isSettled(turn);
  const now = useNow(running);
  const line =
    thread &&
    lineFor({
      thread,
      turn,
      draft,
      blocked,
      waitedMs: running ? (elapsedMs(turn, now) ?? 0) : 0,
    });
  return line ? <DottieBubble key={line} text={line} passing={!running} /> : null;
}
