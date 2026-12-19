"""Company documents in the app: list what search covers, upload a PDF,
remove an uploaded one (documents:manage).

Uploads are written to knowledge_base/uploads/<folder>/ and indexed at
once, so they're searchable as soon as the request returns. The folder
decides who may read the document (app/rag/access.py), exactly as for
the provisioned library in knowledge_base/raw, which stays managed by
the document sync and can't be changed from here.
"""

import logging
import os
import re
import threading
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pymupdf
from sqlalchemy import select, text

from app.auth.context import UserContext
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.connection import engine as db_engine
from app.database.models import DocumentUpload
from app.rag import access as rag_access
from app.rag.ingestion import loader, pipeline
from app.rag.vector_store import TABLE_NAME
from app.services import audit_service

logger = logging.getLogger(__name__)

# One upload or removal at a time: they write files and the index.
_lock = threading.Lock()

_UNSAFE = re.compile(r"[^A-Za-z0-9._ ()-]+")


class DocumentError(Exception):
    """A request the library refuses; status is the HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Upload:
    file_name: str
    data: bytes


def max_upload_bytes() -> int:
    return settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024


def safe_file_name(name: str) -> str:
    """A plain file name ending in .pdf: no folders, no odd characters."""

    base = unicodedata.normalize("NFKC", name or "").replace("\\", "/").split("/")[-1]
    stem, dot, extension = base.rpartition(".")
    if not dot or extension.lower() != "pdf":
        raise DocumentError(422, "Only PDF files can be uploaded.")
    stem = re.sub(r"\s+", " ", _UNSAFE.sub("_", stem)).strip(" ._")
    if not stem:
        raise DocumentError(422, "Give the file a name before uploading it.")
    return f"{stem[:120]}.pdf"


def _check_pdf(data: bytes) -> None:
    if not data:
        raise DocumentError(422, "The file is empty.")
    if len(data) > max_upload_bytes():
        raise DocumentError(413, f"The file is larger than {settings.DOCUMENT_UPLOAD_MAX_MB} MB.")
    if not data.startswith(b"%PDF-"):
        raise DocumentError(422, "This file isn't a PDF.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise DocumentError(
                    422, "This PDF is password-protected. Upload a copy without a password."
                )
            if pdf.page_count == 0:
                raise DocumentError(422, "This PDF has no pages.")
    except DocumentError:
        raise
    except Exception as error:
        raise DocumentError(422, "This PDF can't be opened. It may be damaged.") from error


def folders() -> list[dict[str, str]]:
    """The folders a document can go in, and who may read each."""

    return [
        {
            "folder": folder,
            "access_level": rule.access_level,
            "required_permission": rule.required_permission,
        }
        for folder, rule in rag_access.CATEGORY_ACCESS.items()
    ]


def _indexed_documents() -> list[dict[str, Any]]:
    """One row per document in the search index."""

    query = text(
        f"""
        SELECT source_path, MIN(document_name) AS document_name,
               MIN(category) AS category, MIN(access_level) AS access_level,
               MIN(required_permission) AS required_permission,
               COUNT(*) AS chunks, MAX(page_number) AS pages
        FROM "public"."{TABLE_NAME}"
        GROUP BY source_path
        ORDER BY MIN(category), MIN(document_name)
        """
    )
    try:
        with db_engine.connect() as conn:
            return [dict(row._mapping) for row in conn.execute(query)]
    except Exception:
        # No index yet (nothing ingested on this machine).
        logger.warning("Document index not readable", exc_info=True)
        return []


def list_documents() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        uploads = {row.source_path: row for row in db.scalars(select(DocumentUpload))}

    documents = []
    for row in _indexed_documents():
        upload = uploads.get(row["source_path"])
        documents.append(
            {
                "source_path": row["source_path"],
                "document_name": row["document_name"],
                "folder": row["category"],
                "access_level": row["access_level"],
                "required_permission": row["required_permission"],
                "pages": row["pages"],
                "chunks": row["chunks"],
                "origin": "upload" if upload else "library",
                "size_bytes": upload.size_bytes if upload else None,
                "uploaded_by": upload.uploaded_by_name if upload else None,
                "uploaded_at": upload.uploaded_at if upload else None,
            }
        )
    return documents


def _record(user: UserContext, action: str, status: str, resource: str, **detail) -> None:
    audit_service.record_event(
        action=action, status=status, user=user, resource=resource, detail=detail
    )


def upload_document(
    user: UserContext, folder: str, upload: Upload, *, replace: bool = False
) -> dict[str, Any]:
    folder = (folder or "").strip().lower()
    try:
        if folder not in rag_access.CATEGORY_ACCESS:
            raise DocumentError(422, "Choose one of the listed folders.")
        file_name = safe_file_name(upload.file_name)
        _check_pdf(upload.data)
    except DocumentError as error:
        _record(
            user,
            "document_upload",
            audit_service.FAILURE,
            upload.file_name[:255],
            folder=folder,
            reason=error.message,
        )
        raise

    target = loader.UPLOADS_PATH / folder / file_name
    source_path = loader.relative_source_path(target)

    with _lock:
        exists = target.exists()
        if exists and not replace:
            raise DocumentError(
                409, f"{file_name} is already in {folder}. Replace it, or rename the file."
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        backup = target.with_suffix(".pdf.previous") if exists else None
        if backup:
            os.replace(target, backup)
        partial = target.with_suffix(".pdf.partial")
        partial.write_bytes(upload.data)
        os.replace(partial, target)

        try:
            indexed = pipeline.ingest_document(target)
        except Exception as error:
            target.unlink(missing_ok=True)
            if backup:
                # Put the previous version back, searchable as before.
                os.replace(backup, target)
                try:
                    pipeline.ingest_document(target)
                except Exception:
                    logger.exception("Could not re-index %s after a failed replace", source_path)
            no_text = isinstance(error, ValueError)
            message = (
                "No text could be read from this PDF. If it's a scan, upload a "
                "version with selectable text."
                if no_text
                else "The document couldn't be indexed. Try again in a moment."
            )
            if not no_text:
                logger.exception("Indexing %s failed", source_path)
            _record(
                user,
                "document_upload",
                audit_service.FAILURE,
                source_path,
                folder=folder,
                reason=message,
            )
            raise DocumentError(422 if no_text else 503, message) from error

        if backup:
            backup.unlink(missing_ok=True)

        with SessionLocal() as db:
            row = db.get(DocumentUpload, source_path) or DocumentUpload(source_path=source_path)
            row.folder = folder
            row.file_name = file_name
            row.size_bytes = len(upload.data)
            row.pages = indexed["pages"]
            row.chunks = indexed["chunks"]
            row.uploaded_by = user.user_id
            row.uploaded_by_name = user.username or user.user_id
            row.uploaded_at = _now()
            db.add(row)
            db.commit()

    _record(
        user,
        "document_upload",
        audit_service.SUCCESS,
        source_path,
        folder=folder,
        replaced=exists,
        pages=indexed["pages"],
        chunks=indexed["chunks"],
        size_bytes=len(upload.data),
    )

    access = rag_access.access_for_category(folder)
    return {
        "source_path": source_path,
        "document_name": file_name,
        "folder": folder,
        "access_level": access.access_level,
        "required_permission": access.required_permission,
        "pages": indexed["pages"],
        "chunks": indexed["chunks"],
        "origin": "upload",
        "size_bytes": len(upload.data),
        "uploaded_by": user.username or user.user_id,
        "uploaded_at": _now(),
    }


def delete_upload(user: UserContext, source_path: str) -> None:
    with _lock, SessionLocal() as db:
        row = db.get(DocumentUpload, source_path)
        if row is None:
            indexed = any(d["source_path"] == source_path for d in _indexed_documents())
            if indexed:
                raise DocumentError(
                    409,
                    "This document belongs to the provisioned library. Remove it from "
                    "the secure documents folder and run the document sync.",
                )
            raise DocumentError(404, "This document isn't in the library.")
        folder, file_name = row.folder, row.file_name
        pipeline.remove_document(source_path)
        (loader.UPLOADS_PATH / folder / file_name).unlink(missing_ok=True)
        db.delete(row)
        db.commit()

    _record(user, "document_delete", audit_service.SUCCESS, source_path, folder=folder)


def _now() -> datetime:
    return datetime.now(timezone.utc)
