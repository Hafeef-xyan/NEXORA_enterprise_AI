
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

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


def get_rag_service(request: Request) -> RAGService:
    """The RAG service built at startup."""

    service = getattr(request.app.state, "rag_service", None)

    if service is None:
        raise HTTPException(
            status_code=503,
            detail="The document search service is not available.",
        )

    return service


@router.post("/query", response_model=RAGQueryResponse)
def query_rag(
    request: RAGQueryRequest,
    user: UserContext = Depends(require_permission(KNOWLEDGE_READ)),
    service: RAGService = Depends(get_rag_service),
):
    """Search company documents directly (without the supervisor).

    Only documents the caller may read are searched.
    """

    try:
        result = service.query(request.query, user.permissions)
    except Exception:
        logger.exception("RAG query failed")
        audit_service.record_event(
            action="knowledge_search",
            status=audit_service.FAILURE,
            user=user,
            detail={"query": request.query, "via": "rag_endpoint"},
        )
        raise HTTPException(
            status_code=500,
            detail="RAG query failed",
        )

    audit_service.record_event(
        action="knowledge_search",
        status=audit_service.SUCCESS,
        user=user,
        detail={
            "query": request.query,
            "via": "rag_endpoint",
            "retrieved_count": result["retrieved_count"],
            "sources": [
                f"{source['source_path']}#p{source['page_number']}"
                for source in result["sources"]
            ],
        },
    )

    return result
