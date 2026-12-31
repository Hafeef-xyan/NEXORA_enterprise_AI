from collections.abc import Iterable
from pathlib import Path

from app.rag.retrieval.retriever import DocumentRetriever


def _extract_source_metadata(metadata: dict) -> dict:
    """Extract normalized source metadata with fallback for legacy chunks."""
    source_path = metadata.get("source_path") or metadata.get("source")
    document_name = metadata.get("document_name")
    if not document_name and source_path:
        document_name = Path(str(source_path).replace("\\", "/")).name

    page_number = metadata.get("page_number")
    if page_number is None and metadata.get("page") is not None:
        page_number = int(metadata["page"]) + 1

    return {
        "document_name": document_name,
        "source_path": source_path,
        "page_number": page_number,
        "category": metadata.get("category"),
    }


class RetrievalPipeline:
    def __init__(self, top_k: int = 5):
        self.retriever = DocumentRetriever(top_k=top_k)

    def run(self, query: str, permissions: Iterable[str]) -> dict:
        skipped: list[str] = []
        documents = self.retriever.retrieve(query, permissions, skipped)

        context = "\n\n".join(document.page_content for document in documents)

        sources = [_extract_source_metadata(document.metadata) for document in documents]

        return {
            "query": query,
            "context": context,
            "documents": documents,
            "sources": sources,
            # Models search did without (Cohere over its limit or down).
            "skipped": skipped,
        }
