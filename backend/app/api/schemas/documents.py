from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.api.schemas.rag import DocumentFolder


class LibraryDocument(BaseModel):
    # "nexora_internal/hr/Leave_Policy.pdf" or "uploads/hr/x.pdf".
    source_path: str
    document_name: str
    folder: str
    access_level: str
    required_permission: str
    pages: int | None
    chunks: int
    # "library": provisioned from the secure documents folder; can only
    # be changed there. "upload": added in the app; can be removed.
    origin: Literal["library", "upload"]
    size_bytes: int | None = None
    uploaded_by: str | None = None
    uploaded_at: datetime | None = None


class DocumentLibrary(BaseModel):
    documents: list[LibraryDocument]
    # Every folder a document can go in, and who may read it.
    folders: list[DocumentFolder]
    max_upload_mb: int
