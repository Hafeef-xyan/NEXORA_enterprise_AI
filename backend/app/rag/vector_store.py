"""PGVector store for company document chunks.

Table nexora_document_chunks:
- content, embedding (HNSW index), content_tsv (GIN full-text index)
- real metadata columns, used for access filtering and re-ingestion:
  source_path, document_name, category, department, access_level,
  required_permission, page_number, chunk_index, document_hash
- langchain_metadata (JSON) for the remaining, informational metadata

Access filtering only works on real columns, so the table must have
them. An older table without them is refused at startup; rebuild it
with: python -m app.rag.ingestion.pipeline --rebuild
"""

import asyncio
import sys
from functools import lru_cache
from threading import Thread

from langchain_postgres import Column, PGEngine, PGVectorStore
from langchain_postgres.v2.hybrid_search_config import (
    HybridSearchConfig,
    reciprocal_rank_fusion,
)
from langchain_postgres.v2.indexes import HNSWIndex
from sqlalchemy import text

from app.core.config import settings
from app.database.connection import engine as db_engine
from app.rag.embeddings import get_embedding_model


TABLE_NAME = "nexora_document_chunks"
VECTOR_SIZE = 1024
TSV_COLUMN = "content_tsv"
TSV_LANG = "pg_catalog.english"
TSV_INDEX_NAME = f"{TABLE_NAME}_tsv_idx"
VECTOR_INDEX_NAME = f"{TABLE_NAME}_embedding_hnsw_idx"
DENSE_CANDIDATES = 30

METADATA_COLUMNS = [
    Column("source_path", "TEXT", nullable=False),
    Column("document_name", "TEXT", nullable=False),
    Column("category", "TEXT", nullable=False),
    Column("department", "TEXT"),
    Column("access_level", "TEXT", nullable=False),
    Column("required_permission", "TEXT", nullable=False),
    Column("page_number", "INTEGER"),
    Column("chunk_index", "INTEGER"),
    # sha256 of the source file, to skip unchanged documents.
    Column("document_hash", "TEXT", nullable=False),
]
METADATA_COLUMN_NAMES = [column.name for column in METADATA_COLUMNS]


class VectorStoreSchemaError(RuntimeError):
    """The chunk table exists but lacks the access metadata columns."""


def _ensure_pg_engine_selector_loop() -> None:
    """Use a SelectorEventLoop on PGEngine's private background thread on Windows.

    Avoids mutating the global event loop policy so FastAPI/MCP stdio
    subprocesses retain ProactorEventLoop on Windows.
    """
    if sys.platform == "win32" and PGEngine._default_loop is None:
        loop = asyncio.SelectorEventLoop()
        thread = Thread(target=loop.run_forever, daemon=True)
        thread.start()
        PGEngine._default_loop = loop
        PGEngine._default_thread = thread


def get_hybrid_search_config() -> HybridSearchConfig:
    """Shared hybrid search configuration.

    Used for the full-text column and index. DocumentRetriever runs its
    own keyword query (OR semantics) and fusion, and calls the store for
    the vector half only; primary_top_k caps that half, so it is set to
    the largest candidate pool the retriever asks for.
    """
    return HybridSearchConfig(
        tsv_column=TSV_COLUMN,
        tsv_lang=TSV_LANG,
        fusion_function=reciprocal_rank_fusion,
        primary_top_k=DENSE_CANDIDATES,
        secondary_top_k=DENSE_CANDIDATES,
        index_name=TSV_INDEX_NAME,
        index_type="GIN",
    )


@lru_cache(maxsize=1)
def get_pg_engine() -> PGEngine:
    """Create and reuse the PostgreSQL vector engine."""
    _ensure_pg_engine_selector_loop()

    return PGEngine.from_connection_string(
        url=settings.DATABASE_URL
    )


@lru_cache(maxsize=1)
def get_vector_store() -> PGVectorStore:
    return PGVectorStore.create_sync(
        engine=get_pg_engine(),
        embedding_service=get_embedding_model(),
        table_name=TABLE_NAME,
        metadata_columns=METADATA_COLUMN_NAMES,
        hybrid_search_config=get_hybrid_search_config(),
    )


def _existing_columns() -> set[str] | None:
    """Column names of the chunk table, or None if it does not exist."""

    with db_engine.connect() as conn:
        exists = conn.execute(
            text("SELECT to_regclass(:name)"),
            {"name": f"public.{TABLE_NAME}"},
        ).scalar()

        if exists is None:
            return None

        return {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = :name"
                ),
                {"name": TABLE_NAME},
            )
        }


def drop_vector_table() -> None:
    """Delete the chunk table. Its data is rebuilt from the documents."""

    with db_engine.begin() as conn:
        conn.execute(text(f'DROP TABLE IF EXISTS "public"."{TABLE_NAME}"'))

    get_vector_store.cache_clear()


def initialize_vector_store() -> PGVectorStore:
    """Create the chunk table and its indexes if missing.

    Raises VectorStoreSchemaError for an older table without the
    access metadata columns.
    """

    columns = _existing_columns()

    if columns is None:
        get_pg_engine().init_vectorstore_table(
            table_name=TABLE_NAME,
            vector_size=VECTOR_SIZE,
            metadata_columns=METADATA_COLUMNS,
            hybrid_search_config=get_hybrid_search_config(),
        )
    else:
        missing = set(METADATA_COLUMN_NAMES + [TSV_COLUMN]) - columns

        if missing:
            raise VectorStoreSchemaError(
                f"{TABLE_NAME} is missing columns {sorted(missing)}. "
                "Rebuild it with: "
                "python -m app.rag.ingestion.pipeline --rebuild"
            )

    vector_store = get_vector_store()

    if not vector_store.is_valid_index(TSV_INDEX_NAME):
        vector_store.apply_hybrid_search_index()

    if not vector_store.is_valid_index(VECTOR_INDEX_NAME):
        vector_store.apply_vector_index(
            HNSWIndex(name=VECTOR_INDEX_NAME)
        )

    # Access filter and per-document re-ingestion.
    with db_engine.begin() as conn:
        for column in ("required_permission", "source_path"):
            conn.execute(
                text(
                    f'CREATE INDEX IF NOT EXISTS "{TABLE_NAME}_{column}_idx" '
                    f'ON "public"."{TABLE_NAME}" ("{column}")'
                )
            )

    return vector_store
