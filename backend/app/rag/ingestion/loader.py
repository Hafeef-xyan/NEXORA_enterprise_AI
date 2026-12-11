import hashlib
import logging
from pathlib import Path

from langchain_community.document_loaders import PyMuPDFLoader
from langchain_core.documents import Document

from app.rag.access import access_for_category


logger = logging.getLogger(__name__)

# Resolve the NEXORA project root
PROJECT_ROOT = Path(__file__).resolve().parents[4]

KNOWLEDGE_BASE_PATH = (
    PROJECT_ROOT / "knowledge_base" / "raw"
)


def discover_pdf_files() -> list[Path]:
    """
    Discover all PDF files recursively inside the raw knowledge base.
    """

    if not KNOWLEDGE_BASE_PATH.exists():
        raise FileNotFoundError(
            f"Knowledge base not found: {KNOWLEDGE_BASE_PATH}"
        )

    return sorted(
        path
        for path in KNOWLEDGE_BASE_PATH.rglob("*")
        if path.is_file() and path.suffix.lower() == ".pdf"
    )


def relative_source_path(pdf_path: Path) -> str:
    return pdf_path.relative_to(KNOWLEDGE_BASE_PATH).as_posix()


def category_for(pdf_path: Path) -> str:
    """Folder under the collection, e.g. nexora_internal/<category>/x.pdf."""

    parts = pdf_path.relative_to(KNOWLEDGE_BASE_PATH).parts
    return parts[1] if len(parts) > 2 else "general"


def file_hash(pdf_path: Path) -> str:
    return hashlib.sha256(pdf_path.read_bytes()).hexdigest()


def load_pdf(pdf_path: Path, document_hash: str | None = None) -> list[Document]:
    """Load one PDF, one Document per page, with clean metadata.

    Only the fields below are kept. PyMuPDF's own metadata includes
    absolute file paths of the machine that ran ingestion, which must
    not end up in the database or in answers.
    """

    source_path = relative_source_path(pdf_path)
    category = category_for(pdf_path)
    access = access_for_category(category)
    document_hash = document_hash or file_hash(pdf_path)

    pages = PyMuPDFLoader(str(pdf_path)).load()
    documents = []

    for page in pages:
        documents.append(
            Document(
                page_content=page.page_content,
                metadata={
                    "source_path": source_path,
                    "document_name": pdf_path.name,
                    "category": category,
                    "department": access.department,
                    "access_level": access.access_level,
                    "required_permission": access.required_permission,
                    # PyMuPDFLoader uses zero-based page numbers.
                    "page_number": page.metadata.get("page", 0) + 1,
                    "total_pages": page.metadata.get("total_pages"),
                    "document_hash": document_hash,
                    "file_type": "pdf",
                },
            )
        )

    logger.info("Loaded %s (%d pages)", pdf_path.name, len(documents))

    return documents


def load_pdf_documents() -> list[Document]:
    """Load every PDF in the knowledge base."""

    documents = []

    for pdf_path in discover_pdf_files():
        try:
            documents.extend(load_pdf(pdf_path))
        except Exception:
            logger.exception("Failed to load PDF: %s", pdf_path)

    logger.info("Total extracted pages: %d", len(documents))

    return documents
