"""Question answering over company documents, limited to what the user may read.

Built once at startup (it loads the embedding and reranker models) and
shared by the /rag/query endpoint and the knowledge agent.
"""

import asyncio
from collections.abc import Iterable
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.guardrails.grounding import check_grounding
from app.llm.factory import get_llm
from app.rag.generation.answer_generator import AnswerGenerator
from app.rag.generation.pipeline import GenerationPipeline
from app.rag.retrieval.pipeline import RetrievalPipeline


def _unique_sources(sources: list[dict]) -> list[dict]:
    """One entry per document page, in ranking order.

    sources: one per retrieved passage, in the order the answer model
    saw them (the retrieval pipeline builds them from the same
    documents the context numbers). Each page lists its passages: the
    "Source N" numbers the answer can cite for it, as the context
    formatter numbers them (from 1).
    """

    by_page: dict[tuple, dict] = {}

    for number, source in enumerate(sources, start=1):
        key = (source.get("source_path"), source.get("page_number"))

        if key not in by_page:
            by_page[key] = {
                "document_name": source.get("document_name"),
                "source_path": source.get("source_path"),
                "page_number": source.get("page_number"),
                "category": source.get("category"),
                "passages": [],
            }
        by_page[key]["passages"].append(number)

    return list(by_page.values())


class RAGService:
    def __init__(self, top_k: int = 5):
        self.retrieval_pipeline = RetrievalPipeline(top_k=top_k)
        self.generation_pipeline = GenerationPipeline(
            answer_generator=AnswerGenerator(llm=get_llm("rag"))
        )

    def retrieve(self, query: str, permissions: Iterable[str]) -> dict:
        return self.retrieval_pipeline.run(query, permissions)

    @staticmethod
    def _result(
        query: str,
        retrieved: dict,
        answer: str,
        question: str | None = None,
    ) -> dict[str, Any]:
        documents = retrieved["documents"]
        grounding = (
            check_grounding(
                answer,
                [document.page_content for document in documents],
                question=question or query,
            ).as_dict()
            # Nothing retrieved: the fixed "not available" answer.
            if documents
            else {"grounded": True, "unknown_citations": [], "unsupported_numbers": []}
        )
        return {
            "query": query,
            "answer": answer,
            "grounding": grounding,
            "retrieved_count": len(documents),
            "sources": _unique_sources(retrieved["sources"]),
            "skipped": retrieved["skipped"],
        }

    def query(
        self,
        query: str,
        permissions: Iterable[str],
        question: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve with `query` and answer `question` (default: the query)."""

        retrieved = self.retrieve(query, permissions)
        answer = self.generation_pipeline.run(
            question=question or query,
            documents=retrieved["documents"],
        )

        return self._result(query, retrieved, answer, question)

    async def aquery(
        self,
        query: str,
        permissions: Iterable[str],
        question: str | None = None,
        config: RunnableConfig | None = None,
    ) -> dict[str, Any]:
        """Async version. Retrieval (models, blocking SQL) runs in a thread.

        config: the caller's run config, so the answer can be streamed.
        """

        retrieved = await asyncio.to_thread(
            self.retrieve,
            query,
            list(permissions),
        )
        answer = await self.generation_pipeline.arun(
            question=question or query,
            documents=retrieved["documents"],
            config=config,
        )

        return self._result(query, retrieved, answer, question)
