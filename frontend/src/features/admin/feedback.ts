import type { FeedbackEntry } from "./queries";

/** An answer's Markdown as one plain line, for the feedback list. */
export function plainText(markdown: string): string {
  return markdown
    .replace(/\|?\s*:?-{3,}:?\s*/g, " ")
    .replace(/[*_`#>|]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** A draft entry for backend/evaluation/datasets/routing_eval.json:
 * the rated question, and the agents that answered it. */
export function evalEntry(
  entry: Pick<FeedbackEntry, "id" | "question">,
  agents: readonly string[],
): string {
  return JSON.stringify({ id: `FEEDBACK-${entry.id}`, query: entry.question, agents }, null, 2);
}
