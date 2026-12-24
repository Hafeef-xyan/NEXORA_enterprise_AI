import { ApiError } from "@/lib/api/errors";

import { moodFor, runningAgents } from "./dottie-mood";
import type { ChatEvent } from "./stream";
import { newTurn, turnReducer, type Turn } from "./turn";

const refused = (code: "rate_limited" | "network_error") => new ApiError({ status: 429, code });

function after(turn: Turn, ...events: unknown[]): Turn {
  return events.reduce<Turn>(
    (current, event) => turnReducer(current, { type: "event", event: event as ChatEvent, now: 1 }),
    turn,
  );
}

const ASKED = newTurn("t", "Top sellers?", null, 0);
const PLANNING = after(ASKED, { event: "conversation", data: { conversation_id: "c" } });
const plan = (strategy: string, ...agents: string[]) => ({
  event: "plan",
  data: { strategy, agents, execution_order: agents },
});
const answer = (extra: object = {}) => ({
  event: "answer",
  data: {
    conversation_id: "c",
    message_id: "m",
    answer: "Done.",
    agents: [],
    strategy: "single",
    agent_status: {},
    errors: {},
    needs_clarification: false,
    interrupt: null,
    sources: [],
    ...extra,
  },
});

const mood = (turn: Turn | undefined, draft = "") => moodFor({ turn, draft });

describe("moodFor", () => {
  it("follows an answer from the question to the end", () => {
    const working = after(PLANNING, plan("single", "sales"));
    const writing = after(working, { event: "token", data: { agent: "sales", text: "K" } });
    const done = after(writing, answer());

    expect(mood(undefined)).toBe("hello");
    expect(mood(undefined, "Top")).toBe("listening");
    expect([ASKED, PLANNING, working, writing, done].map((turn) => mood(turn))).toEqual([
      "listening",
      "thinking",
      "working",
      "writing",
      "delighted",
    ]);
    // The next question gets her attention; typing during a run doesn't.
    expect(mood(done, "And stock?")).toBe("listening");
    expect(mood(working, "And stock?")).toBe("working");
  });

  it("greets back, and is firm about what the role does not allow", () => {
    const chat = after(PLANNING, answer({ strategy: "small_talk" }));
    const denied = after(PLANNING, answer({ strategy: "denied" }));
    expect(mood(chat)).toBe("hello");
    expect(mood(denied)).toBe("firm");
    // Not again when the conversation is reopened.
    expect(mood({ ...chat, live: false })).toBe("listening");
    expect(mood({ ...denied, live: false })).toBe("listening");
  });

  it("asks, or keeps a secret, when the answer is paused", () => {
    const paused = (type: string) => after(PLANNING, answer({ interrupt: { type, message: "?" } }));
    expect(mood(paused("clarification"))).toBe("curious");
    expect(mood(paused("confirm_sensitive"))).toBe("discreet");
    expect(moodFor({ turn: undefined, draft: "", awaitingChoice: true })).toBe("discreet");

    const resuming = turnReducer(paused("confirm_sensitive"), {
      type: "resumed",
      approve: true,
      now: 2,
    });
    expect(mood(resuming)).toBe("writing");
  });

  it.each([
    ["HR data", plan("single", "hr"), answer()],
    ["a missing part", plan("parallel", "sales", "finance"), answer({ errors: { finance: "x" } })],
    [
      "figures the data does not back",
      plan("single", "sales"),
      answer({ grounding: { grounded: false } }),
    ],
    ["no agent: refused or not supported", null, answer({ strategy: "none" })],
  ])("does not celebrate %s", (_name, planned, ended) => {
    expect(mood(after(PLANNING, ...(planned ? [planned] : []), ended))).toBe("listening");
  });

  it("does not celebrate a reopened answer", () => {
    const done = after(PLANNING, plan("single", "sales"), answer());
    expect(mood({ ...done, live: false })).toBe("listening");
  });

  it("is sorry for a failure, and for a refusal until the wait is over", () => {
    const failed = turnReducer(PLANNING, {
      type: "failed",
      error: refused("network_error"),
      now: 1,
    });
    expect(mood(failed)).toBe("sorry");
    const limited = { turn: undefined, draft: "Top", notice: refused("rate_limited") };
    expect(moodFor({ ...limited, waitSeconds: 9 })).toBe("sorry");
    expect(moodFor({ ...limited, waitSeconds: 0 })).toBe("listening");
  });
});

describe("runningAgents", () => {
  it("lists only the agents at work", () => {
    const turn = after(PLANNING, plan("sequential", "sales", "inventory"));
    expect(runningAgents(turn)).toEqual(["sales"]);
    expect(
      runningAgents(after(turn, { event: "agent", data: { agent: "sales", status: "completed" } })),
    ).toEqual(["inventory"]);
    expect(runningAgents(undefined)).toEqual([]);
  });
});
