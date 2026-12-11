
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_permission
from app.auth.context import UserContext
from app.auth.rbac import KNOWLEDGE_READ
from app.services import audit_service
from app.api.schemas.rag import (
    RAGQueryRequest,
    RAGQueryResponse,
)
from app.services.rag_service import RAGService


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/rag",
    tags=["RAG"],
)

rag_service = RAGService()


@router.post("/query", response_model=RAGQueryResponse)
def query_rag(
    request: RAGQueryRequest,
    user: UserContext = Depends(require_permission(KNOWLEDGE_READ)),
):
    try:
        result = rag_service.query(request.query)
        audit_service.record_event(
            action="rag_query",
            status=audit_service.SUCCESS,
            user=user,
            detail={"question": request.query},
        )
        return result
    except Exception:
        logger.exception("RAG query failed")
        audit_service.record_event(
            action="rag_query",
            status=audit_service.FAILURE,
            user=user,
            detail={"question": request.query},
        )

        raise HTTPException(
            status_code=500,
            detail="RAG query failed",
        )
