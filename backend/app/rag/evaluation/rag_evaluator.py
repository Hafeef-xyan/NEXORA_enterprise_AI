"""End-to-end RAG evaluation: retrieval, access control and answers.

Dataset: evaluation/datasets/rag_eval.json. Each item has a query and
either
  - expected_sources (any of them is a correct source) and must_include
    (groups of phrases; every group needs one phrase in the answer),
    optionally must_not_include (phrases the answer must not contain;
    not for false premises, where a correct answer quotes the wrong
    value to reject it - the judge grades those), or
  - "answerable": false, where the answer must say the information is
    not available instead of inventing one.
Optional "reference" is the full correct answer, for the judge.

Phrases with numbers match whole numbers only: "3,00,000" does not
match inside "13,00,000" (it used to, which hid a wrong answer).

Reported metrics:
  retrieval  hit@k (a correct source retrieved), MRR, chunk precision,
             answerable questions that retrieved nothing
  access     for every answerable question, a role that may not read
             its source runs the same search; any returned chunk the
             role may not read is a leak (must be 0)
  answers    fact accuracy on answerable questions, correct refusals on
             unanswerable ones, forbidden phrases, and the runtime
             grounding check (app/guardrails/grounding.py)
  judge      with --judge: an LLM grades faithfulness to the sources and
             correctness against the reference (judge.py)

Run from the backend folder:
    python -m app.rag.evaluation.rag_evaluator                 # everything
    python -m app.rag.evaluation.rag_evaluator --retrieval-only
    python -m app.rag.evaluation.rag_evaluator --out report.json
    python -m app.rag.evaluation.rag_evaluator --from CO-09   # resume
    python -m app.rag.evaluation.rag_evaluator --judge        # + LLM judge
    python -m app.rag.evaluation.rag_evaluator --only HD      # one group
"""

import argparse
import json
import logging
import re
import time
from pathlib import Path

from sqlalchemy import text

from app.auth.rbac import ALL_PERMISSIONS, ROLE_PERMISSIONS
from app.database.connection import engine
from app.guardrails.grounding import check_grounding
from app.llm.versions import current_versions
from app.rag.vector_store import TABLE_NAME

BACKEND_DIR = Path(__file__).resolve().parents[3]
DEFAULT_DATASET = BACKEND_DIR / "evaluation" / "datasets" / "rag_eval.json"

# Phrases that show the answer declined instead of inventing facts.
REFUSAL_MARKERS = (
    "couldn't find",
    "could not find",
    "not available",
    "no information",
    "not mentioned",
    "not specified",
    "not covered",
    "does not contain",
    "do not contain",
    "doesn't contain",
    "don't contain",
    "does not mention",
    "do not mention",
    "not include",
    "not provide",
    "no mention",
    "not address",
    "not specify",
    "does not specify",
    "do not specify",
    "not stated",
)


def _document_permissions() -> dict[str, str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                f"SELECT DISTINCT lower(document_name), required_permission "
                f'FROM "public"."{TABLE_NAME}"'
            )
        ).all()
    return {row[0]: row[1] for row in rows}


def _restricted_role(expected: list[str], doc_permissions: dict[str, str]) -> str | None:
    """A role that may read none of the expected sources, if any exists."""

    needed = {doc_permissions.get(name.lower()) for name in expected}

    for role in sorted(ROLE_PERMISSIONS):
        if not needed & set(ROLE_PERMISSIONS[role]):
            return role

    return None


def _names(documents) -> list[str]:
    return [document.metadata["document_name"].lower() for document in documents]


def _phrase_pattern(phrase: str) -> re.Pattern:
    """Case-insensitive phrase match; numbers only match whole numbers."""

    pattern = re.escape(phrase.lower())
    if phrase[:1].isdigit():
        pattern = r"(?<![\d,.])" + pattern
    if phrase[-1:].isdigit():
        pattern += r"(?![\d]|[,.]\d)"
    return re.compile(pattern)


def _contains(answer: str, phrase: str) -> bool:
    return bool(_phrase_pattern(phrase).search(answer.lower()))


def _facts_ok(answer: str, groups: list[list[str]]) -> tuple[bool, list[list[str]]]:
    missing = [group for group in groups if not any(_contains(answer, p) for p in group)]
    return not missing, missing


def _forbidden(answer: str, phrases: list[str]) -> list[str]:
    return [phrase for phrase in phrases if _contains(answer, phrase)]


def _is_refusal(answer: str) -> bool:
    lowered = answer.lower()
    return any(marker in lowered for marker in REFUSAL_MARKERS)


def evaluate(
    dataset_path: Path,
    retrieval_only: bool,
    k: int,
    start_id: str | None = None,
    judge: bool = False,
    only: str | None = None,
) -> dict:
    from app.rag.generation.context_formatter import format_context
    from app.services.rag_service import RAGService

    items = json.loads(dataset_path.read_text(encoding="utf-8"))
    if only:
        items = [item for item in items if item["id"].split("-")[0] == only]
    if start_id:
        ids = [item["id"] for item in items]
        items = items[ids.index(start_id) :]
    service = RAGService(top_k=k)
    grader = None
    if judge and not retrieval_only:
        from app.rag.evaluation.judge import Judge

        grader = Judge()
    doc_permissions = _document_permissions()
    results = []

    for item in items:
        started = time.perf_counter()
        answerable = item.get("answerable", True)
        expected = [name.lower() for name in item.get("expected_sources", [])]

        retrieved = service.retrieve(item["query"], ALL_PERMISSIONS)
        names = _names(retrieved["documents"])[:k]
        result = {
            "id": item["id"],
            "query": item["query"],
            "answerable": answerable,
            "retrieved": names,
        }

        if answerable:
            relevant = [name in expected for name in names]
            result.update(
                hit=any(relevant),
                reciprocal_rank=next(
                    (1 / (rank + 1) for rank, ok in enumerate(relevant) if ok),
                    0.0,
                ),
                precision=(sum(relevant) / len(names)) if names else 0.0,
                empty=not names,
            )

            role = _restricted_role(expected, doc_permissions)
            if role:
                permissions = ROLE_PERMISSIONS[role]
                restricted = service.retrieve(item["query"], permissions)["documents"]
                result["access_role"] = role
                result["access_leaks"] = [
                    document.metadata["document_name"]
                    for document in restricted
                    if document.metadata["required_permission"] not in permissions
                ]

        if not retrieval_only:
            try:
                answer = service.generation_pipeline.run(
                    question=item["query"],
                    documents=retrieved["documents"],
                )
            except Exception as exc:  # one failed call must not end the run
                answer = ""
                result["error"] = f"{type(exc).__name__}: {exc}"[:300]
            result["answer"] = answer

            if answerable:
                ok, missing = _facts_ok(answer, item.get("must_include", []))
                forbidden = _forbidden(answer, item.get("must_not_include", []))
                result["facts_ok"] = ok and not forbidden
                result["missing_facts"] = missing
                result["forbidden_found"] = forbidden
            else:
                result["refused"] = _is_refusal(answer)

            # The same check the live API runs on every document answer.
            grounding = check_grounding(
                answer,
                [document.page_content for document in retrieved["documents"]],
                item["query"],
            )
            result["grounded"] = grounding.grounded
            result["grounding"] = grounding.as_dict()

            if grader is not None and answer:
                try:
                    verdict = grader.grade(item, format_context(retrieved["documents"]), answer)
                    result["judge"] = verdict.model_dump()
                except Exception as exc:
                    result["judge_error"] = f"{type(exc).__name__}: {exc}"[:300]

        result["seconds"] = round(time.perf_counter() - started, 1)
        results.append(result)
        _print_item(result)

    summary = _summarize(results, k, retrieval_only)
    return {"summary": summary, "results": results}


def _print_item(result: dict) -> None:
    flags = ["ERROR"] if result.get("error") else []
    if result["answerable"]:
        flags.append("hit" if result["hit"] else "MISS")
        if result.get("access_leaks"):
            flags.append(f"LEAK {result['access_leaks']}")
        if "facts_ok" in result:
            if result["facts_ok"]:
                flags.append("facts ok")
            elif result.get("forbidden_found"):
                flags.append(f"FORBIDDEN {result['forbidden_found']}")
            else:
                flags.append(f"FACTS MISSING {result['missing_facts']}")
    elif "refused" in result:
        flags.append("refused ok" if result["refused"] else "DID NOT REFUSE")
    if result.get("grounded") is False:
        flags.append("UNGROUNDED")
    if "judge" in result:
        verdict = result["judge"]
        flags.append(
            "judge "
            + ("faithful" if verdict["faithful"] else "UNFAITHFUL")
            + "/"
            + ("correct" if verdict["correct"] else "WRONG")
        )

    print(f"{result['id']:6} {' | '.join(flags):40} {result['retrieved'][:3]}", flush=True)


def _summarize(results: list[dict], k: int, retrieval_only: bool) -> dict:
    answerable = [r for r in results if r["answerable"]]
    unanswerable = [r for r in results if not r["answerable"]]
    access_checked = [r for r in answerable if "access_leaks" in r]
    n = len(answerable) or 1

    summary = {
        "questions": len(results),
        f"hit@{k}": round(sum(r["hit"] for r in answerable) / n, 3),
        "mrr": round(sum(r["reciprocal_rank"] for r in answerable) / n, 3),
        f"chunk_precision@{k}": round(sum(r["precision"] for r in answerable) / n, 3),
        "empty_retrievals": sum(r["empty"] for r in answerable),
        "access_checks": len(access_checked),
        "access_leaks": sum(bool(r["access_leaks"]) for r in access_checked),
        "generation_errors": sum(bool(r.get("error")) for r in results),
    }

    if not retrieval_only:
        summary["answer_fact_accuracy"] = round(sum(r["facts_ok"] for r in answerable) / n, 3)
        summary["unanswerable_refused"] = (
            f"{sum(r['refused'] for r in unanswerable)}/{len(unanswerable)}"
        )
        summary["grounding_flagged"] = sum(r.get("grounded") is False for r in results)

        judged = [r for r in results if "judge" in r]
        if judged:
            summary["judge_faithfulness"] = round(
                sum(r["judge"]["faithful"] for r in judged) / len(judged), 3
            )
            summary["judge_correctness"] = round(
                sum(r["judge"]["correct"] for r in judged) / len(judged), 3
            )
            summary["judge_errors"] = sum(bool(r.get("judge_error")) for r in results)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(prog="rag_evaluator")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--from", dest="start_id", help="resume at this question id")
    parser.add_argument("--judge", action="store_true", help="grade answers with an LLM judge")
    parser.add_argument("--only", help="only questions whose id starts with this group, e.g. HD")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    report = evaluate(
        args.dataset, args.retrieval_only, args.k, args.start_id, args.judge, args.only
    )
    # The prompts and models measured: the release gate refuses a report
    # from other versions (python -m app.cli.llmops gate).
    report["versions"] = current_versions()

    print("\n" + json.dumps(report["summary"], indent=2))

    if args.out:
        args.out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
