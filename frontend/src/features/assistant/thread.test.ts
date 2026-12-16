import { buildThread, storedTurns, type StoredMessage } from "./thread";
import { newTurn, type Turn } from "./turn";

const details = {
  agents: ["knowledge"],
  strategy: "single",
  agent_status: { knowledge: "completed" },
  errors: {},
  sources: [
    {
      document_name: "Leave_Policy.pdf",
      source_path: "hr/Leave_Policy.pdf",
      page_number: 2,
      category: "hr",
      passages: [1],
    },
  ],
  duration_ms: 4_200,
  agent_ms: {},
  contact_choice: null,
};

const user = (content: string): StoredMessage => ({ id: null, role: "user", content });
const assistant = (id: string, content: string, withDetails = true): StoredMessage => ({
  id,
  role: "assistant",
  content,
  details: withDetails ? details : null,
});

function live(id: string, question: string, patch: Partial<Turn> = {}): Turn {
  return { ...newTurn(id, question, "c1", 0), conversationId: "c1", ...patch };
}

describe("storedTurns", () => {
  it("pairs each question with its answer and keeps the stored details", () => {
    const [turn] = storedTurns([user("Leave days?"), assistant("m1", "18 days.")], "c1");

    expect(turn).toMatchObject({
      id: "m1",
      question: "Leave days?",
      live: false,
      phase: "done",
      strategy: "single",
    });
    expect(turn?.answer).toMatchObject({
      message_id: "m1",
      answer: "18 days.",
      duration_ms: 4_200,
    });
    expect(turn?.lanes).toEqual([
      { agent: "knowledge", status: "done", startedAt: null, finishedAt: null, error: null },
    ]);
  });

  it("treats a clarifying question as an answer without details, and a lone question as unanswered", () => {
    const turns = storedTurns(
      [
        user("Revenue please"),
        assistant("m1", "Which period?", false),
        user("January 2017"),
        assistant("m2", "₹ 42.6 L"),
        user("And February?"),
      ],
      "c1",
    );

    expect(turns.map((turn) => [turn.question, turn.phase, turn.strategy])).toEqual([
      ["Revenue please", "done", null],
      ["January 2017", "done", "single"],
      ["And February?", "unanswered", null],
    ]);
  });
});

describe("storedTurns: what a reopened answer remembers", () => {
  it("keeps each agent's time, your rating and your contact-details choice", () => {
    const reply: StoredMessage = {
      id: "m1",
      role: "assistant",
      content: "Ravi: 98765 43210",
      details: {
        ...details,
        agents: ["sales", "finance"],
        agent_status: { sales: "completed", finance: "failed" },
        agent_ms: { sales: 9_100 },
        contact_choice: "shown",
      },
      feedback: { rating: "down", comment: "wrong month" },
    };
    const [turn] = storedTurns([user("Ravi's phone?"), reply], "c1");

    expect(turn!.lanes.map((lane) => [lane.agent, lane.ms])).toEqual([
      ["sales", 9_100],
      // An agent with no stored time shows none.
      ["finance", undefined],
    ]);
    expect(turn!.decision).toBe(true);
    expect(turn!.feedback).toEqual({ rating: "down", comment: "wrong month" });

    const hidden = storedTurns(
      [
        user("Ravi's phone?"),
        { ...reply, details: { ...reply.details!, contact_choice: "hidden" } },
      ],
      "c1",
    );
    expect(hidden[0]!.decision).toBe(false);
  });

  it("reads an answered clarifying question as a question, with no trace", () => {
    const asked: StoredMessage = {
      id: "q1",
      role: "assistant",
      content: "Which period should I use?",
      details: { ...details, strategy: "clarification", agents: [], agent_status: {}, sources: [] },
    };
    const [turn] = storedTurns([user("Revenue?"), asked, user("January 2017")], "c1");

    expect(turn!.clarifying).toBe(true);
    expect(turn!.strategy).toBeNull();
    expect(turn!.answer!.needs_clarification).toBe(true);
  });
});

describe("buildThread", () => {
  const stored = storedTurns(
    [
      user("Leave days?"),
      assistant("m1", "18 days."),
      user("Carry over?"),
      assistant("m2", "Up to 5."),
    ],
    "c1",
  );

  it("puts a live turn with a stored answer in its stored place", () => {
    const finished = live("t1", "Leave days?", {
      phase: "done",
      answer: { ...stored[0]!.answer!, message_id: "m1" },
    });

    const thread = buildThread(stored, [finished]);

    expect(thread.map((turn) => turn.id)).toEqual(["t1", "m2"]);
  });

  it("shows a running question once, even when the server already stored it", () => {
    const withCopy = [...stored, ...storedTurns([user("And sick leave?")], "c1")];
    const running = live("t2", "And sick leave?", { phase: "working" });

    const thread = buildThread(withCopy, [running]);

    expect(thread.map((turn) => turn.id)).toEqual(["m1", "m2", "t2"]);
  });

  it("never takes an older answer to the same question for a copy", () => {
    // Asked again: the first answer stays, the new turn is added.
    const again = live("t3", "Leave days?", { phase: "working" });

    const thread = buildThread(stored, [again]);

    expect(thread.map((turn) => turn.id)).toEqual(["m1", "m2", "t3"]);
  });

  it("keeps the order when a paused turn's clarification is stored before the reply", () => {
    const storedPair = storedTurns(
      [
        user("Revenue please"),
        assistant("c-q", "Which period?", false),
        user("January 2017"),
        assistant("m9", "₹ 42.6 L"),
      ],
      "c1",
    );
    const paused = live("t1", "Revenue please", { phase: "paused" });
    const reply = live("t2", "January 2017", {
      phase: "done",
      answer: { ...storedPair[1]!.answer!, message_id: "m9" },
    });

    expect(buildThread(storedPair, [paused, reply]).map((turn) => turn.id)).toEqual(["t1", "t2"]);
  });
});
