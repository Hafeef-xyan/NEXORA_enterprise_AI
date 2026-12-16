import { CircleCheck } from "lucide-react";

import { Notice } from "@/ui";

import type { ChatAnswer } from "./stream";
import { listJoin } from "./format";

type Grounding = NonNullable<ChatAnswer["grounding"]>;

const AGAINST: Record<Grounding["checked_against"], string> = {
  data: "the data NEXORA read",
  documents: "the documents found",
  both: "the data and documents NEXORA read",
};

/** The grounding check of a finished answer: a quiet line when every
 * figure was found, a notice naming the ones that weren't. */
export function GroundingNote({ grounding }: { grounding: Grounding }) {
  const against = AGAINST[grounding.checked_against];

  if (grounding.grounded) {
    return (
      <p className="flex items-center gap-1.5 text-label text-ink-3">
        <CircleCheck aria-hidden="true" className="size-3.5 text-good" />
        Figures checked against {against}.
      </p>
    );
  }

  const numbers = grounding.unsupported_numbers;
  const citations = grounding.unknown_citations;
  return (
    <Notice tone="attention" title="Check these figures before relying on them">
      {numbers.length > 0 && (
        <p>
          {listJoin(numbers)} {numbers.length === 1 ? "isn’t" : "aren’t"} in {against}. A figure
          like this may be calculated from it, or may be wrong.
        </p>
      )}
      {citations.length > 0 && (
        <p className={numbers.length > 0 ? "mt-1" : undefined}>
          {listJoin(citations.map((n) => `Source ${n}`))}{" "}
          {citations.length === 1 ? "doesn’t" : "don’t"} match any passage found.
        </p>
      )}
    </Notice>
  );
}
