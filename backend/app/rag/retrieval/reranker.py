"""Cross-encoder reranking: scores each (question, chunk) pair jointly.

Selection (threshold, how many to keep) is the retriever's job; this
class only scores and sorts.
"""

from functools import lru_cache

import torch
from langchain_core.documents import Document
from sentence_transformers import CrossEncoder


MODEL_NAME = "BAAI/bge-reranker-base"


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoder:
    device = "cuda" if torch.cuda.is_available() else "cpu"

    return CrossEncoder(
        MODEL_NAME,
        device=device,
    )


class DocumentReranker:
    def __init__(self):
        self.model = get_reranker()

    def rerank_with_scores(
        self,
        query: str,
        documents: list[Document],
    ) -> list[tuple[Document, float]]:
        """Documents with their relevance score (0-1), best first."""

        if not documents:
            return []

        scores = self.model.predict(
            [(query, document.page_content) for document in documents]
        )

        ranked = sorted(
            zip(documents, scores),
            key=lambda item: float(item[1]),
            reverse=True,
        )

        return [(document, float(score)) for document, score in ranked]
