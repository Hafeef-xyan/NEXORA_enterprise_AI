import type { AgentId } from "@/lib/agents";

/**
 * Dottie's script: every line she can say, reviewed here. Nothing is
 * generated, and nothing from a question or an answer goes into a line.
 *
 * Writing a line:
 * - One short sentence or two, warm and dry. She is proud of tidy books.
 * - Say nothing about the answer itself: no figures, no promise that it
 *   is right, no opinion on the business or the person.
 * - No pet names, no nagging, no "I" that pretends to be human.
 * - The screen must already say it plainly: she is not read aloud by
 *   screen readers, so a line may never be the only place for a fact.
 *
 * When she must stay silent is decided in assistant/dottie-line.ts.
 */
export type Moment =
  /** The home screen, before anything is typed. */
  | "greeting"
  /** NEXORA is choosing agents. */
  | "planning"
  /** Several agents are out at once. */
  | "team"
  /** Agents have been out for a while. */
  | "stillLooking"
  /** The answer is being written. */
  | "writing"
  /** A complete, checked answer has arrived. */
  | "done"
  /** NEXORA asked for a detail. */
  | "clarify";

export const LINES: Record<Moment, readonly string[]> = {
  greeting: [
    "Well, hello! Dottie here. The books are open.",
    "Good to see you. Which page shall we start on?",
    "Ink’s wet, pages are straight. Ask away.",
    "Hello again. I kept everything in order.",
  ],
  planning: [
    "Now, who keeps those records…",
    "Let me see whose desk this belongs on.",
    "Hmm. I know just where to look.",
  ],
  team: [
    "Off you go, dots! Bring back receipts.",
    "This one takes teamwork. They’re all on it.",
    "Everyone’s out at once. I do love a busy page.",
  ],
  stillLooking: [
    "Still digging. This cabinet goes back a way.",
    "Not lost, just thorough.",
    "Bear with me. Some pages stick together.",
  ],
  writing: [
    "Hold still, page. I’m writing.",
    "Best handwriting, coming up.",
    "Putting it down in ink.",
  ],
  done: [
    "There it is, with its receipts.",
    "Filed, and right where you can see it.",
    "That’s that page turned.",
  ],
  clarify: [
    "Happy to. I just need one more detail.",
    "Nearly there. One thing to fill in first.",
    "There’s a blank on this form. Would you?",
  ],
};

/** The agents whose work she may talk beside. HR is left out on
 * purpose: pay, attendance and people's records get no remarks. A new
 * agent is silent until someone decides otherwise here. */
export const AGENT_LINES: Partial<Record<AgentId, readonly string[]>> = {
  sales: ["Sales is leafing through the orders.", "Off to the sales desk. Back in a moment."],
  finance: ["Finance has its reading glasses on.", "Finance is on it. They do like a tidy column."],
  operations: [
    "Operations is checking the order book.",
    "Operations is on the case, clipboard in hand.",
  ],
  inventory: ["Inventory is walking the shelves.", "Inventory is out counting. Quietly."],
  knowledge: [
    "Turning the pages of the handbook shelf.",
    "Looking through the documents, page by page.",
  ],
};

/** The same seed always gets the same line, so it never changes while
 * the screen redraws. */
export function pickLine(lines: readonly string[], seed: string): string {
  let hash = 0;
  for (const char of seed) hash = (hash * 31 + char.codePointAt(0)!) >>> 0;
  return lines[hash % lines.length]!;
}
