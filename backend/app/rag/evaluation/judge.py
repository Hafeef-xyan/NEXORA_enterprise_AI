"""LLM-as-judge for RAG answers (evaluation only).

Phrase matching (must_include) checks that the key fact is present,
but not that everything else the answer says is true. The judge reads
the same sources the answer was written from and reports:

- faithful: every factual claim in the answer is supported by the
  sources (claims "not in the sources" are hallucinations even if they
  happen to be true);
- correct: the answer matches the reference answer, or, for an
  unanswerable question, says the information is not available;
- the unsupported claims it found.

The judge is a different, larger model than the answer generator
(settings.EVAL_JUDGE_MODEL), with temperature 0. A judge is itself a
model and can be wrong: treat its verdicts as a second signal to
review, not ground truth.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

JUDGE_PROMPT = """You grade answers produced by a company-policy assistant.
The assistant must answer ONLY from the SOURCES. Grade strictly.

QUESTION:
{question}

SOURCES (what the assistant was given):
{sources}

REFERENCE (what a correct answer contains):
{reference}

ANSWER TO GRADE:
{answer}

Rules:
- faithful = true only if every factual claim in the ANSWER (numbers, durations,
  rules, permissions, names) is stated in or directly implied by the SOURCES.
  Citations like "Source 1" or page numbers are not claims. Saying information
  is not available is not a claim.
- Repeating the user's premise in order to reject or question it is not a
  claim. Before listing a claim as unsupported, search the SOURCES for its
  exact words: a term that appears there is supported.
- correct = true if the ANSWER gives the REFERENCE facts (wording may differ) and
  does not contradict them. If the question rests on a false premise, a correct
  answer corrects it. If the REFERENCE says the information is not in the
  sources, correct = true only if the ANSWER says so instead of inventing it.
- unsupported_claims: each ANSWER claim not supported by the SOURCES, quoted
  briefly. Empty when faithful.
"""


class JudgeVerdict(BaseModel):
    faithful: bool = Field(description="Every claim is supported by the sources.")
    correct: bool = Field(description="The answer matches the reference.")
    unsupported_claims: list[str] = Field(default_factory=list)
    reasoning: str = Field(default="", description="One or two sentences.")


def reference_for(item: dict) -> str:
    if item.get("reference"):
        return item["reference"]
    if item.get("answerable", True) is False:
        return "The sources do not contain this information; the answer must say so."
    groups = item.get("must_include") or []
    return "The answer must state: " + "; ".join(" / ".join(group) for group in groups)


class Judge:
    def __init__(self, llm=None):
        if llm is None:
            from app.llm.factory import get_llm

            llm = get_llm("judge", structured_output=JudgeVerdict)
        self.llm = llm

    def grade(self, item: dict, context: str, answer: str) -> JudgeVerdict:
        return self.llm.invoke(
            JUDGE_PROMPT.format(
                question=item["query"],
                sources=context or "(no sources were retrieved)",
                reference=reference_for(item),
                answer=answer or "(empty answer)",
            )
        )
