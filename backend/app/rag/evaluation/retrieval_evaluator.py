import argparse
import json
from pathlib import Path

from app.auth.rbac import ALL_PERMISSIONS
from app.llm.versions import current_versions
from app.rag.retrieval.pipeline import RetrievalPipeline

BACKEND_DIR = Path(__file__).resolve().parents[3]

DEFAULT_DATASET = BACKEND_DIR / "evaluation" / "datasets" / "retrieval_eval.json"


def normalize_source(source: str | None) -> str:
    """Normalize a source path to a lowercase filename."""
    if not source:
        return ""

    return source.replace("\\", "/").split("/")[-1].lower()


def evaluate_query(
    pipeline: RetrievalPipeline,
    item: dict,
    k: int,
) -> dict:
    # Measures retrieval quality over the whole knowledge base, so it
    # searches with every permission (an administrator's view).
    result = pipeline.run(item["query"], ALL_PERMISSIONS)

    expected_sources = {normalize_source(source) for source in item["expected_sources"]}

    # Preserve chunk ranking. Do not deduplicate by source.
    retrieved_documents = result["documents"][:k]

    retrieved_sources = [
        normalize_source(
            document.metadata.get("document_name")
            or document.metadata.get("source_path")
            or document.metadata.get("source")
        )
        for document in retrieved_documents
    ]

    # A chunk is relevant when its source is an expected source.
    relevant_chunks = [source for source in retrieved_sources if source in expected_sources]

    # Chunk-level Precision@K.
    precision = len(relevant_chunks) / len(retrieved_documents) if retrieved_documents else 0.0

    # Source-level Recall@K:
    # expected source documents found in top K / all expected sources.
    found_sources = set(retrieved_sources) & expected_sources

    recall = len(found_sources) / len(expected_sources) if expected_sources else 0.0

    # Chunk-level MRR: reciprocal rank of the first relevant chunk.
    reciprocal_rank = 0.0

    for rank, source in enumerate(retrieved_sources, start=1):
        if source in expected_sources:
            reciprocal_rank = 1.0 / rank
            break

    return {
        "id": item["id"],
        "query": item["query"],
        "expected_sources": sorted(expected_sources),
        "retrieved_sources": retrieved_sources,
        f"precision@{k}": precision,
        f"source_recall@{k}": recall,
        "mrr": reciprocal_rank,
    }


def indexed_document_names() -> set[str]:
    """Normalized file names of the documents in the index."""

    from sqlalchemy import text

    from app.database.connection import engine
    from app.rag.vector_store import TABLE_NAME

    with engine.connect() as conn:
        rows = conn.execute(
            text(f'SELECT DISTINCT document_name, source_path FROM "public"."{TABLE_NAME}"')
        ).all()
    return {normalize_source(name or path) for name, path in rows}


def evaluate(
    dataset_path: Path = DEFAULT_DATASET,
    k: int = 5,
    indexed_only: bool = False,
    pipeline: RetrievalPipeline | None = None,
) -> dict:
    """Run the retrieval eval; returns {"summary": ..., "results": [...]}.

    indexed_only: skip questions whose expected documents are not in
    the index (the stack indexes the fictional samples, the dataset is
    written for the company library), and report how many were skipped.
    """

    with dataset_path.open("r", encoding="utf-8") as file:
        dataset = json.load(file)

    if not dataset:
        raise ValueError("Evaluation dataset is empty.")

    skipped = 0
    if indexed_only:
        indexed = indexed_document_names()
        kept = [
            item
            for item in dataset
            if {normalize_source(source) for source in item["expected_sources"]} <= indexed
        ]
        skipped = len(dataset) - len(kept)
        dataset = kept

    results = []
    if dataset:
        pipeline = pipeline or RetrievalPipeline(top_k=k)
        results = [evaluate_query(pipeline, item, k) for item in dataset]

    n = len(results) or 1
    summary = {
        "questions": len(results),
        "skipped": skipped,
        f"precision@{k}": round(sum(r[f"precision@{k}"] for r in results) / n, 3),
        f"source_recall@{k}": round(sum(r[f"source_recall@{k}"] for r in results) / n, 3),
        "mrr": round(sum(r["mrr"] for r in results) / n, 3),
    }
    return {"summary": summary, "results": results}


def run_evaluation(
    dataset_path: Path = DEFAULT_DATASET,
    k: int = 5,
) -> dict:
    report = evaluate(dataset_path, k)
    results = report["results"]

    print("\n" + "=" * 60)
    print("NEXORA RETRIEVAL EVALUATION")
    print("=" * 60)

    for result in results:
        print(f"\n{result['id']}: {result['query']}")
        print(f"Expected:  {result['expected_sources']}")
        print(f"Retrieved: {result['retrieved_sources']}")
        print(f"Chunk Precision@{k}: {result[f'precision@{k}']:.3f}")
        print(f"Source Recall@{k}: {result[f'source_recall@{k}']:.3f}")
        print(f"Chunk MRR: {result['mrr']:.3f}")

    print("\n" + "-" * 60)
    print("AGGREGATE RESULTS")
    print("-" * 60)
    print(json.dumps(report["summary"], indent=2))
    print("=" * 60)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate NEXORA RAG retrieval quality")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
        help="Path to retrieval evaluation JSON dataset",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=5,
        help="Number of top retrieved chunks to evaluate",
    )
    parser.add_argument("--out", type=Path, help="write the report (JSON) here")
    args = parser.parse_args()

    report = run_evaluation(dataset_path=args.dataset, k=args.k)
    # The prompts and models measured, as in the other eval reports.
    report["versions"] = current_versions()

    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
