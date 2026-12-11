from collections.abc import Iterable

from langchain_core.documents import Document

from app.rag.access import retrieval_filter
from app.rag.vector_store import get_vector_store
from app.rag.retrieval.reranker import DocumentReranker


class DocumentRetriever:
    def __init__(
        self,
        top_k: int = 5,
        candidate_k: int = 15,
    ):
        self.vector_store = get_vector_store()

        self.top_k = top_k
        self.candidate_k = max(candidate_k, top_k)

        self.reranker = DocumentReranker(
            top_k=self.top_k,
            score_threshold=0.50,
        )

    def retrieve(
        self,
        query: str,
        permissions: Iterable[str],
    ) -> list[Document]:
        """Hybrid search, then rerank, over the chunks the user may read.

        permissions is required on purpose: there is no unfiltered
        search. The access filter is part of the SQL for both the vector
        and the full-text query, so unreadable chunks are never fetched.
        """

        if not query.strip():
            raise ValueError("Query cannot be empty")

        access_filter = retrieval_filter(permissions)

        if access_filter is None:
            return []

        # Stage 1: hybrid retrieval. Passing fts_query turns on the
        # full-text half; without it PGVectorStore searches vectors only.
        candidates = self.vector_store.similarity_search(
            query=query,
            k=self.candidate_k,
            filter=access_filter,
            fts_query=query,
        )

        # Stage 2: Cross-encoder reranking
        return self.reranker.rerank(
            query=query,
            documents=candidates,
        )
