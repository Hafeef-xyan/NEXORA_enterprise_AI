"""End-to-end RAG evaluation: retrieval, access control and answers.

Dataset: evaluation/datasets/rag_eval.json. Each item has a query and
either
  - expected_sources (any of them is a correct source) and must_include
    (groups of phrases; every group needs one phrase in the answer), or
  - "answerable": false, where the answer must say the information is
    not available instead of inventing one.

Reported metrics:
  retrieval  hit@k (a correct source retrieved), MRR, chunk precision,
             answerable questions that retrieved nothing
  access     for every answerable question, a role that may not read
             its source runs the same search; any returned chunk the
             role may not read is a leak (must be 0)
  answers    fact accuracy on answerable questions, correct refusals on
             unanswerable ones

Run from the backend folder:
    python -m app.rag.evaluation.rag_evaluator                 # everything
    python -m app.rag.evaluation.rag_evaluator --retrieval-only
    python -m app.rag.evaluation.rag_evaluator --out report.json
    python -m app.rag.evaluation.rag_evaluator --from CO-09   # resume
"""

import argparse
import json
import logging
import time
from pathlib import Path

from sqlalchemy import text

from app.auth.rbac import ALL_PERMISSIONS, ROLE_PERMISSIONS
from app.database.connection import engine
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
)


def _document_permissions() -> dict[str, str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                f'SELECT DISTINCT lower(document_name), required_permission '
                f'FROM "public"."{TABLE_NAME}"'
            )
        ).all()
    return {name: permission for name, permission in rows}


def _restricted_role(expected: list[str], doc_permissions: dict[str, str]) -> str | None:
    """A role that may read none of the expected sources, if any exists."""

    needed = {doc_permissions.get(name.lower()) for name in expected}

    for role in sorted(ROLE_PERMISSIONS):
        if not needed & set(ROLE_PERMISSIONS[role]):
            return role

    return None


def _names(documents) -> list[str]:
    return [document.metadata["document_name"].lower() for document in documents]


def _facts_ok(answer: str, groups: list[list[str]]) -> tuple[bool, list[list[str]]]:
    lowered = answer.lower()
    missing = [group for group in groups if not any(p.lower() in lowered for p in group)]
    return not missing, missing


def _is_refusal(answer: str) -> bool:
    lowered = answer.lower()
    return any(marker in lowered for marker in REFUSAL_MARKERS)


def evaluate(
    dataset_path: Path,
    retrieval_only: bool,
    k: int,
    start_id: str | None = None,
) -> dict:
    from app.services.rag_service import RAGService

    items = json.loads(dataset_path.read_text(encoding="utf-8"))
    if start_id:
        ids = [item["id"] for item in items]
        items = items[ids.index(start_id):]
    service = RAGService(top_k=k)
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
                result["facts_ok"] = ok
                result["missing_facts"] = missing
            else:
                result["refused"] = _is_refusal(answer)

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
            flags.append("facts ok" if result["facts_ok"] else f"FACTS MISSING {result['missing_facts']}")
    elif "refused" in result:
        flags.append("refused ok" if result["refused"] else "DID NOT REFUSE")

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
        summary["answer_fact_accuracy"] = round(
            sum(r["facts_ok"] for r in answerable) / n, 3
        )
        summary["unanswerable_refused"] = (
            f"{sum(r['refused'] for r in unanswerable)}/{len(unanswerable)}"
        )

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(prog="rag_evaluator")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--from", dest="start_id", help="resume at this question id")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    report = evaluate(args.dataset, args.retrieval_only, args.k, args.start_id)

    print("\n" + json.dumps(report["summary"], indent=2))

    if args.out:
        args.out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
