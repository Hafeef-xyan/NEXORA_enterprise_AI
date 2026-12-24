import type { ApiError } from "@/lib/api/errors";

import type { ChatAnswer, ChatEvent, NoAgents, Strategy } from "./stream";

/**
 * One question and everything shown for it: the plan's agents as lanes,
 * the draft while the answer is written, the final answer, or why there
 * is none. Live turns are built from stream events by `turnReducer`;
 * reopened ones from the stored messages (thread.ts), so the screen
 * renders both the same way.
 */

export type LaneStatus = "waiting" | "working" | "done" | "failed" | "stopped";

export interface Lane {
  agent: string;
  status: LaneStatus;
  /** Epoch ms; null when unknown (reopened answers keep no timings). */
  startedAt: number | null;
  finishedAt: number | null;
  /** The server's safe message for a failed agent. */
  error: string | null;
  /** How long it ran, as stored with a reopened answer (no clock). */
  ms?: number;
}

export type TurnPhase =
  /** Sent; the server has not answered yet. */
  | "sending"
  /** The supervisor is choosing agents. */
  | "planning"
  /** Agents are running. */
  | "working"
  /** The answer is being written (tokens arriving, or synthesis). */
  | "writing"
  | "done"
  /** Answered, but waiting on the person (clarification, contact details). */
  | "paused"
  /** The person chose to show or hide contact details; the answer is
   * being finished. */
  | "resuming"
  | "stopped"
  | "failed"
  /** A stored question with no stored answer (stopped or failed earlier). */
  | "unanswered";

export interface TurnError {
  message: string;
  code: string | null;
  requestId: string | null;
}

export interface Turn {
  /** Client id for live turns; the answer's message id for stored ones. */
  id: string;
  question: string;
  conversationId: string | null;
  /** Live turns are run in this tab; stored ones come from the API. */
  live: boolean;
  phase: TurnPhase;
  /** Epoch ms; null for stored turns. */
  askedAt: number | null;
  finishedAt: number | null;
  /** Null when nothing is known about how the answer was made
   * (clarifying questions, answers stored before details existed). */
  strategy: Strategy | NoAgents | null;
  lanes: Lane[];
  draft: string;
  answer: ChatAnswer | null;
  error: TurnError | null;
  /** The person's choice on a contact-details pause: show (true) or
   * keep hidden (false); null until they choose. */
  decision: boolean | null;
  /** A reopened clarifying question NEXORA asked instead of answering. */
  clarifying?: boolean;
  /** The person's own rating of a reopened answer. */
  feedback?: { rating: "up" | "down"; comment?: string | null } | null;
}

export type TurnAction =
  | { type: "event"; event: ChatEvent; now: number }
  /** Continue a turn paused on contact details. */
  | { type: "resumed"; approve: boolean; now: number }
  | { type: "stopped"; now: number }
  | { type: "failed"; error: ApiError | TurnError; now: number };

export function newTurn(
  id: string,
  question: string,
  conversationId: string | null,
  now: number,
): Turn {
  return {
    id,
    question,
    conversationId,
    live: true,
    phase: "sending",
    askedAt: now,
    finishedAt: null,
    strategy: null,
    lanes: [],
    draft: "",
    answer: null,
    error: null,
    decision: null,
  };
}

/** A greeting or thanks, answered in kind: nothing was looked up. */
export const isSmallTalk = (turn: Turn): boolean => turn.strategy === "small_talk";

/** A turn that ended: the screen stops its clocks and offers no Stop. */
export function isSettled(turn: Turn): boolean {
  return (
    turn.phase === "done" ||
    turn.phase === "paused" ||
    turn.phase === "stopped" ||
    turn.phase === "failed" ||
    turn.phase === "unanswered"
  );
}

function laneFromStatus(status: string): LaneStatus {
  return status === "completed" ? "done" : "failed";
}

function finishLanes(lanes: Lane[], answer: ChatAnswer, now: number): Lane[] {
  const byAgent = new Map(lanes.map((lane) => [lane.agent, lane]));
  const agents = [...lanes.map((lane) => lane.agent)];
  for (const agent of answer.agents) if (!byAgent.has(agent)) agents.push(agent);

  return agents.map((agent) => {
    const lane = byAgent.get(agent) ?? {
      agent,
      status: "waiting" as LaneStatus,
      startedAt: null,
      finishedAt: null,
      error: null,
    };
    const reported = answer.agent_status[agent];
    const status: LaneStatus = reported ? laneFromStatus(reported) : lane.status;
    return {
      ...lane,
      status: status === "working" || status === "waiting" ? "done" : status,
      finishedAt: lane.finishedAt ?? (lane.startedAt === null ? null : now),
      error: answer.errors[agent] ?? lane.error,
    };
  });
}

function applyEvent(turn: Turn, event: ChatEvent, now: number): Turn {
  switch (event.event) {
    case "conversation":
      return {
        ...turn,
        conversationId: event.data.conversation_id,
        // A resumed turn is past planning already.
        phase: turn.phase === "sending" ? "planning" : turn.phase,
      };

    case "plan": {
      const { strategy, agents, execution_order } = event.data;
      const order =
        strategy === "sequential" && execution_order.length > 0 ? execution_order : agents;
      const lanes = order.map((agent, index): Lane => ({
        agent,
        // A sequential plan runs one agent at a time, in order.
        status: strategy === "sequential" && index > 0 ? "waiting" : "working",
        startedAt: strategy === "sequential" && index > 0 ? null : now,
        finishedAt: null,
        error: null,
      }));
      return { ...turn, strategy, lanes, phase: "working" };
    }

    case "agent": {
      const { agent, status, error } = event.data;
      let startNext = turn.strategy === "sequential";
      const lanes = turn.lanes.map((lane): Lane => {
        if (lane.agent === agent) {
          return {
            ...lane,
            status: laneFromStatus(status),
            finishedAt: now,
            startedAt: lane.startedAt ?? now,
            error: error ?? null,
          };
        }
        return lane;
      });
      // Sequential: the next waiting agent starts when one finishes.
      const next = lanes.map((lane) => {
        if (startNext && lane.status === "waiting") {
          startNext = false;
          return { ...lane, status: "working" as LaneStatus, startedAt: now };
        }
        return lane;
      });
      const allFinished = next.every((lane) => lane.status === "done" || lane.status === "failed");
      return {
        ...turn,
        lanes: next,
        // Every agent is in: what is left is writing the answer.
        phase: allFinished && turn.phase === "working" ? "writing" : turn.phase,
      };
    }

    case "token":
      return { ...turn, draft: turn.draft + event.data.text, phase: "writing" };

    case "token_reset":
      return { ...turn, draft: "" };

    case "answer": {
      // After a contact-details choice the server reports the whole
      // answer's time, the part before the choice included.
      const answer = event.data;
      return {
        ...turn,
        conversationId: answer.conversation_id,
        answer,
        draft: "",
        strategy: (answer.strategy as Strategy | NoAgents) ?? turn.strategy,
        lanes: finishLanes(turn.lanes, answer, now),
        phase: answer.interrupt ? "paused" : "done",
        finishedAt: now,
      };
    }

    case "error":
      return failTurn(turn, { message: event.data.message, code: null, requestId: null }, now);
  }
}

function failTurn(turn: Turn, error: TurnError, now: number): Turn {
  // Finishing a paused answer failed: it is still paused on the server,
  // so offer the same choice again, with what went wrong.
  if (turn.phase === "resuming") {
    return { ...turn, phase: "paused", decision: null, error: error.message ? error : null };
  }
  return {
    ...turn,
    phase: "failed",
    error,
    finishedAt: now,
    lanes: turn.lanes.map((lane) =>
      lane.status === "working" || lane.status === "waiting"
        ? { ...lane, status: "stopped", finishedAt: lane.startedAt === null ? null : now }
        : lane,
    ),
  };
}

function toTurnError(error: ApiError | TurnError): TurnError {
  if ("status" in error) {
    return { message: error.message, code: error.code, requestId: error.requestId };
  }
  return error;
}

export function turnReducer(turn: Turn, action: TurnAction): Turn {
  if (action.type === "resumed") {
    return turn.phase === "paused"
      ? { ...turn, phase: "resuming", decision: action.approve, error: null }
      : turn;
  }
  // Nothing else changes a turn that has ended.
  if (isSettled(turn)) return turn;

  switch (action.type) {
    case "event":
      return applyEvent(turn, action.event, action.now);
    case "failed":
      return failTurn(turn, toTurnError(action.error), action.now);
    case "stopped": {
      const ended = failTurn(turn, { message: "", code: null, requestId: null }, action.now);
      return ended.phase === "paused" ? ended : { ...ended, phase: "stopped", error: null };
    }
  }
}

/** How long the turn took or has taken so far, in ms. */
export function elapsedMs(turn: Turn, now: number): number | null {
  if (turn.answer?.duration_ms != null) return turn.answer.duration_ms;
  if (turn.askedAt === null) return null;
  return (turn.finishedAt ?? now) - turn.askedAt;
}

/** How long one agent took or has taken so far, in ms. */
export function laneMs(lane: Lane, now: number): number | null {
  if (lane.ms !== undefined) return lane.ms;
  if (lane.startedAt === null) return null;
  return (lane.finishedAt ?? now) - lane.startedAt;
}
