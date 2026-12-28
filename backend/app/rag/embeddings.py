"""Embeddings for document search (EMBEDDING_PROVIDER).

local   Qwen3-Embedding-0.6B on this machine
cohere  Cohere's API (COHERE_EMBEDDING_MODEL)

Both give vectors of 1024 numbers, so the chunk table is the same, but
their vectors can't be compared: each chunk records the model that wrote
it, and the next index run re-embeds every document after a change.
"""

import math
from functools import lru_cache

from langchain_core.embeddings import Embeddings

from app.core.config import settings
from app.rag import cohere

LOCAL_MODEL = "Qwen/Qwen3-Embedding-0.6B"
MODEL_NAME = (
    settings.COHERE_EMBEDDING_MODEL if settings.EMBEDDING_PROVIDER == "cohere" else LOCAL_MODEL
)
DIMENSIONS = 1024

# Task instruction used when embedding user queries
QUERY_INSTRUCTION = (
    "Given a question about an enterprise business operation, "
    "retrieve relevant company documents, policies, SOPs, "
    "and operational procedures that answer the question."
)


class QwenEmbeddings(Embeddings):
    """
    Local embedding implementation using Qwen3-Embedding-0.6B.
    """

    def __init__(self):
        # Here, not at the top: with Cohere, PyTorch is never loaded.
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(LOCAL_MODEL)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """
        Generate embeddings for document chunks.
        """

        vectors = self.model.encode(
            texts,
            batch_size=16,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        """
        Generate an instruction-aware embedding for a user query.
        """

        query = f"Instruct: {QUERY_INSTRUCTION}\nQuery: {text}"

        vector = self.model.encode(
            query, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False
        )

        return vector.tolist()


def _unit_length(vector: list[float]) -> list[float]:
    """Cohere doesn't say its shortened vectors have length 1; make sure."""

    length = math.hypot(*vector)
    return [value / length for value in vector] if length else vector


class CohereEmbeddings(Embeddings):
    # Cohere's limit for one call.
    MAX_TEXTS = 96
    # Waits for the per-minute limit while indexing.
    INDEXING_RETRIES = 4

    def _embed(self, texts: list[str], input_type: str, retries: int) -> list[list[float]]:
        answer = cohere.post(
            "/embed",
            {
                "model": settings.COHERE_EMBEDDING_MODEL,
                "input_type": input_type,
                "texts": texts,
                "output_dimension": DIMENSIONS,
                "embedding_types": ["float"],
            },
            retries=retries,
        )
        return [_unit_length(vector) for vector in answer["embeddings"]["float"]]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.MAX_TEXTS):
            batch = texts[start : start + self.MAX_TEXTS]
            vectors += self._embed(batch, "search_document", self.INDEXING_RETRIES)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "search_query", retries=0)[0]


@lru_cache(maxsize=1)
def get_embedding_model() -> Embeddings:
    """
    Load the embedding model once and reuse it.
    """

    return CohereEmbeddings() if settings.EMBEDDING_PROVIDER == "cohere" else QwenEmbeddings()
