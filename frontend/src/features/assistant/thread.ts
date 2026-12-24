import type { Schema } from "@/lib/api/client";

import type { ChatAnswer, NoAgents, Strategy } from "./stream";
import type { Lane, Turn } from "./turn";

export type StoredMessage = Schema<"ConversationMessage">;

/**
 * Stored messages as turns: each question with the answer that follows
 * it. A clarifying question counts as that question's answer, and the
 * person's reply starts the next turn. A question with no answer after
 * it (stopped, or failed) is "unanswered".
 *
 * While the conversation waits for the person, its last answer says
 * what for (pending), and that turn is "paused" as it was live: a
 * clarifying question, or an answer preview (not stored yet, so no id)
 * waiting for the contact-details choice.
 */
export function storedTurns(messages: StoredMessage[], conversationId: string): Turn[] {
  const turns: Turn[] = [];

  for (let index = 0; index < messages.length; index++) {
    const message = messages[index];
    if (message?.role !== "user") continue;

    const next = messages[index + 1];
    const reply = next?.role === "assistant" ? next : null;
    if (reply) index++;

    turns.push(storedTurn(message, reply, conversationId, turns.length));
  }

  return turns;
}

function storedTurn(
  question: StoredMessage,
  reply: StoredMessage | null,
  conversationId: string,
  position: number,
): Turn {
  const details = reply?.details ?? null;
  const pending = reply?.pending ?? null;
  const clarifying = details?.strategy === "clarification";
  const lanes: Lane[] = (details?.agents ?? []).map((agent) => {
    const ms = details?.agent_ms[agent];
    return {
      agent,
      status: details?.agent_status[agent] === "completed" ? "done" : "failed",
      startedAt: null,
      finishedAt: null,
      error: details?.errors[agent] ?? null,
      ...(ms === undefined ? {} : { ms }),
    };
  });
  const choice = details?.contact_choice ?? null;

  const answer: ChatAnswer | null = reply
    ? {
        conversation_id: conversationId,
        message_id: reply.id,
        answer: reply.content,
        agents: details?.agents ?? [],
        strategy: details?.strategy ?? "none",
        agent_status: details?.agent_status ?? {},
        errors: details?.errors ?? {},
        needs_clarification: pending?.type === "clarification" || clarifying,
        interrupt: pending,
        sources: details?.sources ?? [],
        duration_ms: details?.duration_ms ?? null,
        grounding: details?.grounding ?? null,
      }
    : null;

  return {
    id: reply?.id ?? `stored-${position}`,
    question: question.content,
    conversationId,
    live: false,
    phase: reply ? (pending ? "paused" : "done") : "unanswered",
    askedAt: null,
    finishedAt: null,
    strategy: details && !clarifying ? (details.strategy as Strategy | NoAgents) : null,
    lanes,
    draft: "",
    answer,
    error: null,
    decision: choice === null ? null : choice === "shown",
    clarifying,
    feedback: reply?.feedback ?? null,
  };
}

/**
 * The thread to show: stored turns, with the live turns of this tab
 * (in the order asked).
 *
 * The server stores a question as soon as its turn starts, so a live
 * turn may already have a stored copy. It replaces that copy in place
 * (the live turn has the timings and the draft):
 * - matched by answer message id once its answer is stored;
 * - otherwise (running, paused, stopped, failed) by question text,
 *   against a stored turn with no stored answer of its own (none,
 *   paused, or a clarifying question), and only among
 *   the most recent stored turns, one per live turn. An older answer
 *   to the same question is never taken for a copy.
 * Live turns with no stored copy go at the end.
 */
export function buildThread(stored: Turn[], live: Turn[]): Turn[] {
  const thread = [...stored];
  const tail: Turn[] = [];
  let searchFrom = Math.max(0, stored.length - live.length);

  for (const turn of live) {
    const messageId = turn.answer?.message_id;
    let index = messageId
      ? thread.findIndex((entry) => !entry.live && entry.answer?.message_id === messageId)
      : -1;

    if (index === -1) {
      index = thread.findIndex(
        (entry, position) =>
          position >= searchFrom &&
          !entry.live &&
          entry.question === turn.question &&
          (entry.phase === "unanswered" || entry.phase === "paused" || entry.strategy === null),
      );
    }

    if (index === -1) {
      tail.push(turn);
    } else {
      thread[index] = turn;
      searchFrom = Math.max(searchFrom, index + 1);
    }
  }

  return [...thread, ...tail];
}
