"""Hybrid retrieval over the chunks a user may read.

1. Vector search (HNSW) and keyword search (Postgres
   full text) each return candidates. The keyword query matches ANY of
   the question's words, ranked by how many match and how often: the
   library's own full-text half requires EVERY word, so natural
   questions almost never matched.
2. Both lists are fused with reciprocal rank fusion (RRF): a chunk
   found by both rises; one found by only one search still competes.
3. A reranker scores the fused candidates. The best min_k
   chunks are always kept, and further chunks while they score above
   the relevance threshold, up to top_k. The reranker scores short or
   informal questions ("office timings?") very low even for the right
   chunk, so a hard threshold alone dropped correct answers. The answer
   prompt decides whether the kept chunks answer the question, and says
   so when they don't.

Both searches put the access filter in their SQL, so chunks the user
may not read are never fetched.

When Cohere does the embedding or ranking and can't (over its limit, or
unreachable), search carries on with what is left: keyword search only,
or the fused order without scores.
"""

import logging
from collections.abc import Iterable
from typing import Any

from langchain_core.documents import Document
from sqlalchemy import text

from app.core.metrics import RAG_DURATION
from app.core.tracing import observe
from app.database.connection import engine as db_engine
from app.rag.access import retrieval_filter
from app.rag.cohere import CohereError
from app.rag.retrieval.reranker import build_reranker
from app.rag.vector_store import (
    DENSE_CANDIDATES,
    METADATA_COLUMN_NAMES,
    TABLE_NAME,
    TSV_COLUMN,
    TSV_LANG,
    get_vector_store,
)

logger = logging.getLogger(__name__)

RRF_K = 60

# OR-query from the question: plainto_tsquery normalises the words
# (stemming, stop words) and joins them with '&'; switching to '|'
# matches chunks containing any of them. ts_rank_cd with normalisation
# 1 favours chunks matching more of the words, dampened by length.
_KEYWORD_SQL = text(
    f"""
    WITH q AS (
        SELECT NULLIF(
            replace(plainto_tsquery('{TSV_LANG}', :query)::text, ' & ', ' | '),
            ''
        )::tsquery AS query
    )
    SELECT c.langchain_id, c.content, c.langchain_metadata,
           {", ".join(f'c."{name}"' for name in METADATA_COLUMN_NAMES)},
           ts_rank_cd(c."{TSV_COLUMN}", q.query, 1) AS rank
    FROM "public"."{TABLE_NAME}" c, q
    WHERE q.query IS NOT NULL
      AND c."{TSV_COLUMN}" @@ q.query
      AND c.required_permission = ANY(:permissions)
    ORDER BY rank DESC
    LIMIT :limit
    """
)


def _key(document: Document) -> tuple:
    meta = document.metadata
    return meta.get("source_path"), meta.get("chunk_index")


def _row_to_document(row) -> Document:
    mapping = row._mapping
    metadata = dict(mapping["langchain_metadata"] or {})
    metadata.update({name: mapping[name] for name in METADATA_COLUMN_NAMES})

    return Document(
        id=str(mapping["langchain_id"]),
        page_content=mapping["content"],
        metadata=metadata,
    )


def reciprocal_rank_fusion(*rankings: list[Document], k: int = RRF_K) -> list[Document]:
    scores: dict[tuple, float] = {}
    documents: dict[tuple, Document] = {}

    for ranking in rankings:
        for rank, document in enumerate(ranking):
            key = _key(document)
            documents.setdefault(key, document)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)

    order = sorted(scores, key=lambda key: scores[key], reverse=True)
    return [documents[key] for key in order]


def _describe(documents: list[Document]) -> list[dict[str, Any]]:
    """Where each chunk comes from, for the trace (not its text)."""

    return [
        {
            "source": document.metadata.get("document_name")
            or document.metadata.get("source_path"),
            "page": document.metadata.get("page_number"),
            "score": document.metadata.get("relevance_score"),
        }
        for document in documents
    ]


class DocumentRetriever:
    def __init__(
        self,
        top_k: int = 5,
        dense_k: int = 20,
        keyword_k: int = 20,
        rerank_k: int = 20,
        score_threshold: float = 0.5,
        min_k: int = 3,
    ):
        self.vector_store = get_vector_store()
        self.reranker = build_reranker()

        self.top_k = top_k
        self.dense_k = min(max(dense_k, top_k), DENSE_CANDIDATES)
        self.keyword_k = max(keyword_k, top_k)
        self.rerank_k = max(rerank_k, top_k)
        self.score_threshold = score_threshold
        self.min_k = min(min_k, top_k)

    # Stage 1 ---------------------------------------------------------

    def dense_search(self, query: str, access_filter: dict) -> list[Document]:
        return self.vector_store.similarity_search(
            query=query,
            k=self.dense_k,
            filter=access_filter,
        )

    def keyword_search(self, query: str, permissions: list[str]) -> list[Document]:
        with db_engine.connect() as conn:
            rows = conn.execute(
                _KEYWORD_SQL,
                {"query": query, "permissions": permissions, "limit": self.keyword_k},
            ).all()

        return [_row_to_document(row) for row in rows]

    def candidates(
        self, query: str, permissions: Iterable[str], skipped: list[str] | None = None
    ) -> list[Document]:
        """Fused vector and keyword candidates, best first."""

        allowed = sorted(set(permissions))
        access_filter = retrieval_filter(allowed)

        if access_filter is None:
            return []

        try:
            dense = self.dense_search(query, access_filter)
        except CohereError as error:
            logger.warning("Searching by keywords only: %s", error)
            if skipped is not None:
                skipped.append("embedding")
            dense = []

        return reciprocal_rank_fusion(dense, self.keyword_search(query, allowed))

    # Stage 2 ---------------------------------------------------------

    def select(self, scored: list[tuple[Document, float]]) -> list[Document]:
        """The best min_k, then any others above the threshold, up to top_k."""

        return [
            document
            for rank, (document, score) in enumerate(scored)
            if rank < self.min_k or score >= self.score_threshold
        ][: self.top_k]

    def retrieve(
        self,
        query: str,
        permissions: Iterable[str],
        skipped: list[str] | None = None,
    ) -> list[Document]:
        """Hybrid search, then rerank, over the chunks the user may read.

        permissions is required on purpose: there is no unfiltered
        search. skipped: gets the name of each model ("embedding",
        "reranker") that couldn't be used.
        """

        if not query.strip():
            raise ValueError("Query cannot be empty")

        # Both stages are steps of the chat turn's Langfuse trace: which
        # chunks were found and how the reranker scored them.
        with (
            RAG_DURATION.time(),
            observe("document_search", "retriever", {"query": query}) as found,
        ):
            candidates = self.candidates(query, permissions, skipped)[: self.rerank_k]

            with observe("rerank", "span", {"candidates": _describe(candidates)}) as ranked:
                try:
                    scored = self.reranker.rerank_with_scores(query=query, documents=candidates)
                except CohereError as error:
                    logger.warning("Documents were not ranked: %s", error)
                    if skipped is not None:
                        skipped.append("reranker")
                    # Best guess first already; no scores to select by.
                    selected = candidates[: self.top_k]
                    ranked({"not_ranked": str(error)})
                    found(_describe(selected))
                    return selected
                ranked(
                    [
                        {**_describe([document])[0], "score": round(score, 4)}
                        for document, score in scored
                    ]
                )

            for document, score in scored:
                document.metadata["relevance_score"] = round(score, 4)

            selected = self.select(scored)
            found(_describe(selected))

        return selected
