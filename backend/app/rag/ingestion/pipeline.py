"""Load knowledge-base PDFs into the vector store.

Incremental by default:
- a document whose file and access rule are unchanged is skipped;
- a changed document has all its old chunks deleted, then is stored
  again (so no stale chunks survive an edit);
- chunks of documents that no longer exist are deleted.

Run from the backend folder:

    python -m app.rag.ingestion.pipeline            # update
    python -m app.rag.ingestion.pipeline --rebuild  # drop and rebuild

Changing the chunking logic (with a new CHUNKER_VERSION) or the
embedding model re-ingests every document automatically: each chunk
records the model that embedded it. Use --rebuild after changing the
table layout.
"""

import argparse
import logging
from dataclasses import dataclass, field

import pymupdf
from sqlalchemy import text

from app.database.connection import engine as db_engine
from app.rag.access import access_for_category
from app.rag.embeddings import MODEL_NAME as EMBEDDING_MODEL
from app.rag.embeddings import get_embedding_model
from app.rag.ingestion.chunker import chunk_document
from app.rag.ingestion.loader import (
    category_for,
    discover_pdf_files,
    document_fingerprint,
    load_pdf,
    relative_source_path,
)
from app.rag.vector_store import (
    TABLE_NAME,
    drop_vector_table,
    initialize_vector_store,
)

logger = logging.getLogger(__name__)


@dataclass
class IngestionResult:
    total_files: int = 0
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    total_chunks_written: int = 0


def _stored_fingerprints() -> dict[str, tuple]:
    """source_path -> (document_hash, required_permission, access_level,
    department, embedding_model)."""

    query = text(
        f"""
        SELECT DISTINCT source_path, document_hash, required_permission,
               access_level, department, embedding_model
        FROM "public"."{TABLE_NAME}"
        """
    )

    with db_engine.connect() as conn:
        rows = conn.execute(query).all()

    fingerprints: dict[str, tuple] = {}

    for row in rows:
        fingerprint = tuple(row[1:])
        # More than one fingerprint for a document means a partial or
        # mixed earlier run: treat it as changed.
        if row.source_path in fingerprints and fingerprints[row.source_path] != fingerprint:
            fingerprint = ("mixed",)
        fingerprints[row.source_path] = fingerprint

    return fingerprints


def _delete_documents(source_paths: list[str]) -> None:
    if not source_paths:
        return

    with db_engine.begin() as conn:
        conn.execute(
            text(f'DELETE FROM "public"."{TABLE_NAME}" WHERE source_path = ANY(:paths)'),
            {"paths": source_paths},
        )


def _store_document(vector_store, pdf_path, document_hash: str) -> int:
    """Replace one document's chunks with fresh ones. Returns how many
    chunks were written; raises if the PDF has no readable text."""

    source_path = relative_source_path(pdf_path)
    pages, metadata = load_pdf(pdf_path, document_hash)
    chunks = chunk_document(pages, metadata)

    if not chunks:
        raise ValueError("no text extracted")
    for chunk in chunks:
        chunk.metadata["embedding_model"] = EMBEDDING_MODEL

    # Embed before deleting anything: when the embedding API fails, the
    # version stored before stays searchable.
    texts = [chunk.page_content for chunk in chunks]
    embeddings = get_embedding_model().embed_documents(texts)

    # Replace the document: every old chunk goes.
    _delete_documents([source_path])
    vector_store.add_embeddings(
        texts=texts,
        embeddings=embeddings,
        metadatas=[chunk.metadata for chunk in chunks],
        ids=[chunk.metadata["chunk_id"] for chunk in chunks],
    )
    return len(chunks)


def ingest_document(pdf_path) -> dict:
    """Index one document now (an upload), without touching others.

    Returns {"chunks": n, "pages": n}. Raises ValueError when the PDF
    has no readable text (a scan, say): nothing is stored then.
    """

    vector_store = initialize_vector_store()
    document_hash = document_fingerprint(pdf_path)
    chunks = _store_document(vector_store, pdf_path, document_hash)
    with pymupdf.open(pdf_path) as pdf:
        pages = pdf.page_count
    return {"chunks": chunks, "pages": pages}


def remove_document(source_path: str) -> None:
    """Delete one document's chunks."""

    initialize_vector_store()
    _delete_documents([source_path])


def run_ingestion_pipeline(rebuild: bool = False) -> IngestionResult:
    logger.info("Starting NEXORA ingestion pipeline (rebuild=%s)", rebuild)

    pdf_files = discover_pdf_files()

    if not pdf_files:
        raise ValueError("No PDF documents found in the knowledge base")

    if rebuild:
        drop_vector_table()

    vector_store = initialize_vector_store()
    stored = _stored_fingerprints()
    result = IngestionResult(total_files=len(pdf_files))

    for pdf_path in pdf_files:
        source_path = relative_source_path(pdf_path)
        access = access_for_category(category_for(pdf_path))
        document_hash = document_fingerprint(pdf_path)
        fingerprint = (
            document_hash,
            access.required_permission,
            access.access_level,
            access.department,
            EMBEDDING_MODEL,
        )

        if stored.get(source_path) == fingerprint:
            result.unchanged.append(source_path)
            continue

        try:
            written = _store_document(vector_store, pdf_path, document_hash)
        except Exception:
            logger.exception("Failed to ingest %s", source_path)
            result.failed.append(source_path)
            continue

        result.total_chunks_written += written
        (result.updated if source_path in stored else result.added).append(source_path)
        print(f"Stored {source_path} ({written} chunks)", flush=True)

    current = {relative_source_path(path) for path in pdf_files}
    result.removed = sorted(set(stored) - current)
    _delete_documents(result.removed)

    logger.info(
        "Ingestion done: %d added, %d updated, %d unchanged, "
        "%d removed, %d failed, %d chunks written",
        len(result.added),
        len(result.updated),
        len(result.unchanged),
        len(result.removed),
        len(result.failed),
        result.total_chunks_written,
    )

    return result


def main() -> int:
    parser = argparse.ArgumentParser(prog="ingestion")
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Drop the chunk table and ingest every document again.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    # Imported here: runs imports this module. Records the run and a
    # retrieval check after it.
    from app.rag.ingestion.runs import index_and_record

    result = index_and_record(rebuild=args.rebuild)

    print(
        f"Files: {result.total_files} | added {len(result.added)}, "
        f"updated {len(result.updated)}, unchanged {len(result.unchanged)}, "
        f"removed {len(result.removed)}, failed {len(result.failed)} | "
        f"chunks written: {result.total_chunks_written}"
    )

    return 1 if result.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
