"""Index the documents, check retrieval, and record the run.

Every reindex (the setup job, `python -m app.cli.documents sync`,
`python -m app.rag.ingestion.pipeline`) goes through index_and_record:

1. run the ingestion pipeline;
2. run the retrieval eval over the questions whose documents are in
   the index, so a reindex that hurts search is caught at once;
3. store both in app_document_index_runs.

The API reports the latest run as Prometheus metrics (app.core.metrics),
with alerts when it failed or retrieval dropped.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from app.database.connection import SessionLocal
from app.database.models import DocumentIndexRun
from app.rag.embeddings import MODEL_NAME as EMBEDDING_MODEL
from app.rag.ingestion.chunker import CHUNKER_VERSION
from app.rag.ingestion.pipeline import IngestionResult, run_ingestion_pipeline

logger = logging.getLogger(__name__)


def retrieval_check() -> dict[str, Any] | None:
    """The retrieval eval's summary over the indexed documents, or None
    when it could not run. Never fails the reindex."""

    from app.rag.evaluation.retrieval_evaluator import evaluate

    try:
        return evaluate(indexed_only=True)["summary"]
    except Exception:
        logger.exception("The retrieval eval after reindexing failed")
        return None


def record_run(
    result: IngestionResult,
    started_at: datetime,
    retrieval: dict[str, Any] | None,
) -> DocumentIndexRun:
    run = DocumentIndexRun(
        started_at=started_at,
        finished_at=datetime.now(UTC),
        outcome="failed" if result.failed else "ok",
        embedding_model=EMBEDDING_MODEL,
        chunker_version=CHUNKER_VERSION,
        documents={
            "added": len(result.added),
            "updated": len(result.updated),
            "unchanged": len(result.unchanged),
            "removed": len(result.removed),
            "failed": len(result.failed),
        },
        chunks_written=result.total_chunks_written,
        retrieval=retrieval,
    )
    with SessionLocal() as db:
        db.add(run)
        db.commit()
        db.refresh(run)
    return run


def index_and_record(rebuild: bool = False) -> IngestionResult:
    """Reindex, check retrieval, record the run. Returns the pipeline's result."""

    started_at = datetime.now(UTC)
    result = run_ingestion_pipeline(rebuild=rebuild)
    retrieval = retrieval_check()
    record_run(result, started_at, retrieval)

    if retrieval is None:
        print("Retrieval check: could not run (see the log).")
    elif retrieval["questions"] == 0:
        print(
            "Retrieval check: no eval question's documents are indexed "
            f"({retrieval['skipped']} skipped)."
        )
    else:
        print(
            f"Retrieval check: source recall@5 {retrieval['source_recall@5']}, "
            f"MRR {retrieval['mrr']} over {retrieval['questions']} questions "
            f"({retrieval['skipped']} skipped: their documents are not indexed)."
        )
    return result
