import { ApiError } from "@/lib/api/errors";

import type { ChatAnswer, ChatEvent } from "./stream";
import { elapsedMs, laneMs, newTurn, turnReducer, type Turn } from "./turn";

function answer(overrides: Partial<ChatAnswer> = {}): ChatAnswer {
  return {
    conversation_id: "c1",
    message_id: "m1",
    answer: "Final answer.",
    agents: ["sales", "inventory"],
    strategy: "parallel",
    agent_status: { sales: "completed", inventory: "completed" },
    errors: {},
    needs_clarification: false,
    interrupt: null,
    sources: [],
    duration_ms: 21000,
    ...overrides,
  };
}

function play(events: [number, ChatEvent][], turn: Turn = newTurn("t1", "Q", null, 0)): Turn {
  return events.reduce(
    (current, [now, event]) => turnReducer(current, { type: "event", event, now }),
    turn,
  );
}

describe("turnReducer", () => {
  it("runs a parallel plan: lanes start together and finish on their own", () => {
    const turn = play([
      [100, { event: "conversation", data: { conversation_id: "c1" } }],
      [
        500,
        {
          event: "plan",
          data: { strategy: "parallel", agents: ["sales", "inventory"], execution_order: [] },
        },
      ],
      [10_300, { event: "agent", data: { agent: "sales", status: "completed" } }],
    ]);

    expect(turn.conversationId).toBe("c1");
    expect(turn.phase).toBe("working");
    expect(turn.lanes.map((lane) => [lane.agent, lane.status])).toEqual([
      ["sales", "done"],
      ["inventory", "working"],
    ]);
    expect(laneMs(turn.lanes[0]!, 99_999)).toBe(9_800);
    expect(laneMs(turn.lanes[1]!, 12_900)).toBe(12_400);
  });

  it("runs a sequential plan one agent at a time, in execution order", () => {
    const planned = play([
      [
        0,
        {
          event: "plan",
          data: {
            strategy: "sequential",
            agents: ["inventory", "sales"],
            execution_order: ["sales", "inventory"],
          },
        },
      ],
    ]);
    expect(planned.lanes.map((lane) => [lane.agent, lane.status])).toEqual([
      ["sales", "working"],
      ["inventory", "waiting"],
    ]);

    const next = play(
      [[4_000, { event: "agent", data: { agent: "sales", status: "completed" } }]],
      planned,
    );
    expect(next.lanes[1]).toMatchObject({ status: "working", startedAt: 4_000 });
  });

  it("writes a draft, clears it on token_reset, and lets the answer replace it", () => {
    const writing = play([
      [0, { event: "plan", data: { strategy: "single", agents: ["sales"], execution_order: [] } }],
      [1, { event: "token", data: { agent: "sales", text: "Kochi " } }],
      [2, { event: "token_reset", data: {} }],
      [3, { event: "token", data: { agent: "sales", text: "Revenue " } }],
      [4, { event: "token", data: { agent: "sales", text: "was" } }],
    ]);
    expect(writing.phase).toBe("writing");
    expect(writing.draft).toBe("Revenue was");

    const done = play(
      [
        [
          5,
          {
            event: "answer",
            data: answer({ agents: ["sales"], agent_status: { sales: "completed" } }),
          },
        ],
      ],
      writing,
    );
    expect(done.phase).toBe("done");
    expect(done.draft).toBe("");
    expect(done.answer?.answer).toBe("Final answer.");
    expect(done.lanes[0]).toMatchObject({ status: "done", finishedAt: 5 });
  });

  it("moves to writing once every agent is in", () => {
    const turn = play([
      [
        0,
        {
          event: "plan",
          data: { strategy: "parallel", agents: ["sales", "finance"], execution_order: [] },
        },
      ],
      [1, { event: "agent", data: { agent: "sales", status: "completed" } }],
      [
        2,
        {
          event: "agent",
          data: { agent: "finance", status: "failed", error: "Finance data is unavailable." },
        },
      ],
    ]);

    expect(turn.phase).toBe("writing");
    expect(turn.lanes[1]).toMatchObject({
      status: "failed",
      error: "Finance data is unavailable.",
    });
  });

  it("pauses on an interrupt and keeps the preview as the answer", () => {
    const turn = play([
      [
        0,
        {
          event: "answer",
          data: answer({
            message_id: null,
            answer: "Phone: [restricted]",
            interrupt: { type: "confirm_sensitive", message: "Show contact details?" },
          }),
        },
      ],
    ]);

    expect(turn.phase).toBe("paused");
    expect(turn.answer?.interrupt?.type).toBe("confirm_sensitive");
  });

  it("fails on an error event, an API error, and ignores anything after it ends", () => {
    const failed = play([
      [0, { event: "plan", data: { strategy: "single", agents: ["sales"], execution_order: [] } }],
      [9, { event: "error", data: { message: "The request failed. Please try again." } }],
    ]);
    expect(failed).toMatchObject({ phase: "failed", finishedAt: 9 });
    expect(failed.error?.message).toBe("The request failed. Please try again.");
    expect(failed.lanes[0]?.status).toBe("stopped");

    // A settled turn does not change again.
    expect(play([[10, { event: "answer", data: answer() }]], failed)).toBe(failed);

    const limited = turnReducer(newTurn("t2", "Q", null, 0), {
      type: "failed",
      error: new ApiError({ status: 429, code: "rate_limited", requestId: "req-1" }),
      now: 1,
    });
    expect(limited.error).toMatchObject({ code: "rate_limited", requestId: "req-1" });
  });

  it("stops: running lanes end as stopped, with no error to show", () => {
    const running = play([
      [
        0,
        {
          event: "plan",
          data: { strategy: "parallel", agents: ["sales", "finance"], execution_order: [] },
        },
      ],
      [5, { event: "agent", data: { agent: "sales", status: "completed" } }],
    ]);
    const stopped = turnReducer(running, { type: "stopped", now: 8 });

    expect(stopped).toMatchObject({ phase: "stopped", error: null, finishedAt: 8 });
    expect(stopped.lanes.map((lane) => lane.status)).toEqual(["done", "stopped"]);
  });

  it("reports elapsed time live, then the server's duration", () => {
    const turn = newTurn("t1", "Q", null, 1_000);
    expect(elapsedMs(turn, 4_000)).toBe(3_000);
    const done = play([[5_000, { event: "answer", data: answer({ duration_ms: 3_900 }) }]], turn);
    expect(elapsedMs(done, 99_000)).toBe(3_900);
  });
});

describe("resuming a paused turn", () => {
  const paused = () =>
    play([
      [0, { event: "conversation", data: { conversation_id: "c1" } }],
      [1, { event: "plan", data: { strategy: "single", agents: ["sales"], execution_order: [] } }],
      [2_000, { event: "agent", data: { agent: "sales", status: "completed" } }],
      [
        3_000,
        {
          event: "answer",
          data: answer({
            message_id: null,
            answer: "Malabar Traders, ••••@••••",
            agents: ["sales"],
            agent_status: { sales: "completed" },
            interrupt: { type: "confirm_sensitive", message: "Show contact details?" },
            duration_ms: 3_000,
          }),
        },
      ],
    ]);

  it("finishes the same turn, with the person's choice and the whole wait", () => {
    const resuming = turnReducer(paused(), { type: "resumed", approve: true, now: 9_000 });
    expect(resuming).toMatchObject({ phase: "resuming", decision: true });

    const done = play(
      [
        [9_100, { event: "conversation", data: { conversation_id: "c1" } }],
        [
          9_400,
          {
            event: "answer",
            data: answer({
              message_id: "m2",
              answer: "Malabar Traders, ops@malabar.example",
              agents: ["sales"],
              agent_status: { sales: "completed" },
              // The server's time for the whole answer.
              duration_ms: 3_400,
            }),
          },
        ],
      ],
      resuming,
    );

    expect(done).toMatchObject({ phase: "done", decision: true });
    expect(done.answer).toMatchObject({ message_id: "m2", duration_ms: 3_400 });
    expect(done.lanes.map((lane) => lane.status)).toEqual(["done"]);
  });

  it("offers the choice again when finishing fails or is stopped", () => {
    const resuming = turnReducer(paused(), { type: "resumed", approve: false, now: 9_000 });

    const failed = turnReducer(resuming, {
      type: "failed",
      error: { message: "The request failed. Please try again.", code: null, requestId: null },
      now: 9_500,
    });
    expect(failed).toMatchObject({ phase: "paused", decision: null });
    expect(failed.error?.message).toBe("The request failed. Please try again.");
    expect(failed.answer?.interrupt?.type).toBe("confirm_sensitive");

    const stopped = turnReducer(resuming, { type: "stopped", now: 9_500 });
    expect(stopped).toMatchObject({ phase: "paused", decision: null, error: null });
  });

  it("only resumes a paused turn", () => {
    const running = newTurn("t1", "Q", null, 0);
    expect(turnReducer(running, { type: "resumed", approve: true, now: 1 })).toBe(running);
  });
});
