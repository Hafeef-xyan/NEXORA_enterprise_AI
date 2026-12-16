"""The documents admin screen: what document search covers, uploads,
and removing uploads (documents:manage)."""

import asyncio

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from app.api.deps import require_permission
from app.api.schemas.documents import DocumentLibrary, LibraryDocument
from app.auth.context import UserContext
from app.auth.rbac import DOCUMENTS_MANAGE
from app.core.config import settings
from app.services import document_service
from app.services.document_service import DocumentError, Upload


router = APIRouter(prefix="/admin/documents", tags=["Documents"])

manage_documents = require_permission(DOCUMENTS_MANAGE)


def _error(error: DocumentError) -> HTTPException:
    return HTTPException(status_code=error.status, detail=error.message)


@router.get("", response_model=DocumentLibrary)
async def list_documents(user: UserContext = Depends(manage_documents)):
    """Every document search covers, library and uploads alike."""

    documents = await asyncio.to_thread(document_service.list_documents)
    return {
        "documents": documents,
        "folders": document_service.folders(),
        "max_upload_mb": settings.DOCUMENT_UPLOAD_MAX_MB,
    }


@router.post("", response_model=LibraryDocument, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    folder: str = Form(..., max_length=64),
    replace: bool = Form(False),
    user: UserContext = Depends(manage_documents),
):
    """Upload a PDF into a folder; it's searchable when this returns.

    The folder decides who may read it. A file of the same name in the
    folder is refused unless replace is true.
    """

    # One byte past the limit is enough to know it's too large.
    data = await file.read(document_service.max_upload_bytes() + 1)
    try:
        return await asyncio.to_thread(
            document_service.upload_document,
            user,
            folder,
            Upload(file_name=file.filename or "", data=data),
            replace=replace,
        )
    except DocumentError as error:
        raise _error(error) from error


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    path: str = Query(..., max_length=500, description="The document's source_path."),
    user: UserContext = Depends(manage_documents),
):
    """Remove an uploaded document from search. Library documents are
    refused (409): they're managed in the secure documents folder."""

    try:
        await asyncio.to_thread(document_service.delete_upload, user, path)
    except DocumentError as error:
        raise _error(error) from error
