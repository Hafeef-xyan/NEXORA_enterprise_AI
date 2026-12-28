"""Reranking: scores each (question, chunk) pair jointly, from 0 to 1.

RERANKER_PROVIDER picks who scores: a cross-encoder on this machine
("local") or Cohere's API ("cohere"). Selection (threshold, how many to
keep) is the retriever's job; this only scores and sorts.
"""

from functools import lru_cache
from typing import TYPE_CHECKING, Protocol

from langchain_core.documents import Document

from app.core.config import settings
from app.rag import cohere

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder


def reranker_name() -> str:
    if settings.RERANKER_PROVIDER == "cohere":
        return settings.COHERE_RERANKER_MODEL
    return settings.RAG_RERANKER_MODEL


@lru_cache(maxsize=2)
def get_reranker(model_name: str) -> CrossEncoder:
    # Here, not at the top: with Cohere, PyTorch is never loaded.
    import torch
    from sentence_transformers import CrossEncoder

    device = "cuda" if torch.cuda.is_available() else "cpu"

    return CrossEncoder(
        model_name,
        device=device,
    )


class Reranker(Protocol):
    def rerank_with_scores(
        self, query: str, documents: list[Document]
    ) -> list[tuple[Document, float]]:
        """Documents with their relevance score (0-1), best first."""


class DocumentReranker:
    def __init__(self, model_name: str | None = None):
        self.model = get_reranker(model_name or settings.RAG_RERANKER_MODEL)

    def rerank_with_scores(
        self,
        query: str,
        documents: list[Document],
    ) -> list[tuple[Document, float]]:
        """Documents with their relevance score (0-1), best first."""

        if not documents:
            return []

        scores = self.model.predict([(query, document.page_content) for document in documents])

        ranked = sorted(
            zip(documents, scores, strict=True),
            key=lambda item: float(item[1]),
            reverse=True,
        )

        return [(document, float(score)) for document, score in ranked]


class CohereReranker:
    def rerank_with_scores(
        self, query: str, documents: list[Document]
    ) -> list[tuple[Document, float]]:
        if not documents:
            return []

        answer = cohere.post(
            "/rerank",
            {
                "model": settings.COHERE_RERANKER_MODEL,
                "query": query,
                "documents": [document.page_content for document in documents],
            },
        )
        # Cohere sorts them, best first.
        return [
            (documents[result["index"]], float(result["relevance_score"]))
            for result in answer["results"]
        ]


def build_reranker() -> Reranker:
    return CohereReranker() if settings.RERANKER_PROVIDER == "cohere" else DocumentReranker()
