import { AGENT_LINES, LINES } from "@/features/dottie/lines";

import { lineFor } from "./dottie-line";
import { newTurn, type Lane, type Turn, type TurnPhase } from "./turn";

const lane = (agent: string, status: Lane["status"] = "done"): Lane => ({
  agent,
  status,
  startedAt: 0,
  finishedAt: null,
  error: null,
});
const ANSWER = { answer: "Done.", errors: {}, interrupt: null } as unknown as Turn["answer"];

function turn(phase: TurnPhase, lanes: Lane[] = [], extra: Partial<Turn> = {}): Turn {
  return {
    ...newTurn("t", "Top sellers?", "c", 0),
    phase,
    lanes,
    strategy: "single",
    answer: phase === "done" || phase === "paused" ? ANSWER : null,
    ...extra,
  };
}
const say = (current: Turn, more: Partial<Parameters<typeof lineFor>[0]> = {}) =>
  lineFor({ thread: [current], turn: current, draft: "", ...more });

const asking = (type: string) =>
  ({ ...ANSWER, interrupt: { type, message: "?" } }) as Turn["answer"];

describe("lineFor", () => {
  it("has a word for each moment", () => {
    expect(LINES.planning).toContain(say(turn("planning")));
    expect(AGENT_LINES.sales).toContain(say(turn("working", [lane("sales", "working")])));
    const team = turn("working", [lane("sales", "working"), lane("inventory", "working")]);
    expect(LINES.team).toContain(say(team));
    expect(LINES.stillLooking).toContain(say(team, { waitedMs: 30_000 }));
    expect(LINES.writing).toContain(say(turn("writing", [lane("sales")])));
    expect(LINES.done).toContain(say(turn("done", [lane("sales")])));
    expect(LINES.clarify).toContain(say(turn("paused", [], { answer: asking("clarification") })));
  });

  it.each<[string, Turn]>([
    ["HR at work", turn("working", [lane("hr", "working")])],
    ["HR beside another agent", turn("writing", [lane("sales"), lane("hr")])],
    ["an HR answer", turn("done", [lane("hr")])],
    ["an agent this version does not know", turn("done", [lane("legal")])],
    ["a contact-details choice", turn("paused", [], { answer: asking("confirm_sensitive") })],
    ["contact details that were shown", turn("done", [lane("sales")], { decision: true })],
    ["an error", turn("failed")],
    ["a stopped question", turn("stopped")],
    [
      "a missing part",
      turn("done", [lane("sales")], {
        answer: { ...ANSWER, errors: { finance: "x" } } as Turn["answer"],
      }),
    ],
    [
      "figures the data does not back",
      turn("done", [lane("sales")], {
        answer: { ...ANSWER, grounding: { grounded: false } } as Turn["answer"],
      }),
    ],
    ["an answer from no agent (refused, not supported)", turn("done")],
    ["a reopened answer", turn("done", [lane("sales")], { live: false })],
  ])("stays silent beside %s", (_name, current) => {
    expect(say(current)).toBeNull();
  });

  it("stays silent for the rest of a conversation with a sensitive answer in it", () => {
    const next = turn("planning");
    for (const earlier of [
      turn("done", [lane("hr")], { live: false }),
      turn("done", [lane("sales")], { live: false, decision: false }),
      // Stored before answers recorded their agents.
      turn("done", [], { live: false, strategy: null }),
    ]) {
      expect(lineFor({ thread: [earlier, next], turn: next, draft: "" })).toBeNull();
    }
    const fine = turn("done", [lane("sales")], { live: false });
    expect(lineFor({ thread: [fine, next], turn: next, draft: "" })).not.toBeNull();
  });

  it("does not interrupt typing or a refusal", () => {
    const done = turn("done", [lane("sales")]);
    expect(say(done, { draft: "And" })).toBeNull();
    expect(say(done, { blocked: true })).toBeNull();
  });
});
