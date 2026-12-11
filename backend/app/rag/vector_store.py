import asyncio
import sys
from functools import lru_cache
from threading import Thread

from langchain_postgres import PGEngine, PGVectorStore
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
    """Return the shared hybrid search configuration for NEXORA."""
    return HybridSearchConfig(
        tsv_column=TSV_COLUMN,
        tsv_lang=TSV_LANG,
        fusion_function=reciprocal_rank_fusion,
        primary_top_k=10,
        secondary_top_k=10,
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
    engine = get_pg_engine()
    embedding_model = get_embedding_model()

    return PGVectorStore.create_sync(
        engine=engine,
        embedding_service=embedding_model,
        table_name=TABLE_NAME,
        hybrid_search_config=get_hybrid_search_config(),
    )


def _ensure_table_and_tsv_column() -> bool:
    """Check whether the vector table exists; if so, ensure content_tsv exists."""
    with db_engine.begin() as conn:
        exists_result = conn.execute(
            text("SELECT to_regclass(:table_name)"),
            {"table_name": f"public.{TABLE_NAME}"},
        )
        table_exists = exists_result.scalar() is not None

        if table_exists:
            col_result = conn.execute(
                text(
                    """
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = :table_name
                      AND column_name = :column_name
                    """
                ),
                {"table_name": TABLE_NAME, "column_name": TSV_COLUMN},
            )
            if col_result.first() is None:
                conn.execute(
                    text(
                        f'ALTER TABLE "public"."{TABLE_NAME}" '
                        f'ADD COLUMN "{TSV_COLUMN}" TSVECTOR'
                    )
                )
                conn.execute(
                    text(
                        f'UPDATE "public"."{TABLE_NAME}" '
                        f'SET "{TSV_COLUMN}" = to_tsvector(\'{TSV_LANG}\', "content") '
                        f'WHERE "{TSV_COLUMN}" IS NULL'
                    )
                )
                conn.execute(
                    text(
                        f'ALTER TABLE "public"."{TABLE_NAME}" '
                        f'ALTER COLUMN "{TSV_COLUMN}" SET NOT NULL'
                    )
                )

        return table_exists


def initialize_vector_store() -> PGVectorStore:
    """Create the vector table, content_tsv column, and search indexes if missing."""
    pg_engine = get_pg_engine()
    hybrid_config = get_hybrid_search_config()

    table_exists = _ensure_table_and_tsv_column()
    if not table_exists:
        pg_engine.init_vectorstore_table(
            table_name=TABLE_NAME,
            vector_size=VECTOR_SIZE,
            hybrid_search_config=hybrid_config,
        )

    vector_store = get_vector_store()

    if not vector_store.is_valid_index(TSV_INDEX_NAME):
        vector_store.apply_hybrid_search_index()

    if not vector_store.is_valid_index(VECTOR_INDEX_NAME):
        vector_store.apply_vector_index(
            HNSWIndex(name=VECTOR_INDEX_NAME)
        )

    return vector_store


def store_documents(documents):
    """
    Generate embeddings and store LangChain documents.
    """

    vector_store = get_vector_store()

    return vector_store.add_documents(
        documents=documents
    )


def search_similar_documents(
    query: str,
    k: int = 5
):
    """
    Retrieve the most relevant documents for a query.
    """

    vector_store = get_vector_store()

    return vector_store.similarity_search(
        query=query,
        k=k
    )
