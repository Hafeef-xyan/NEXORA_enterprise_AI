import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import require_permission
from app.api.rate_limit import chat_rate_limit
from app.api.schemas.rag import (
    DocumentFolder,
    RAGQueryRequest,
    RAGQueryResponse,
)
from app.auth.context import UserContext
from app.auth.rbac import KNOWLEDGE_READ
from app.core.config import settings
from app.guardrails.output import mask_sensitive
from app.llm.capacity import model_slot
from app.rag.access import readable_folders
from app.services import audit_service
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


# One shared dependency, so FastAPI runs the permission check once.
require_knowledge_read = require_permission(KNOWLEDGE_READ)


@router.get("/folders", response_model=list[DocumentFolder])
def list_folders(
    user: UserContext = Depends(require_knowledge_read),
):
    """The document folders the caller's searches cover.

    Folders the caller may not read are left out. Documents in folders
    nobody has classified need knowledge:restricted and are listed only
    for those who hold it, under their own folder names.
    """

    return readable_folders(user.permissions)


@router.post("/query", response_model=RAGQueryResponse)
async def query_rag(
    request: RAGQueryRequest,
    user: UserContext = Depends(require_knowledge_read),
    _limited: UserContext = Depends(chat_rate_limit),
    # Shares the model slots with chat: 503 busy when none is free.
    _slot: None = Depends(model_slot),
    service: RAGService = Depends(get_rag_service),
):
    """Search company documents directly (without the supervisor).

    Only documents the caller may read are searched. Shares the chat
    rate limit, since it also runs the answer model.
    """

    try:
        result = await asyncio.wait_for(
            service.aquery(request.query, user.permissions),
            timeout=settings.RAG_REQUEST_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        audit_service.record_event(
            action="knowledge_search",
            status=audit_service.FAILURE,
            user=user,
            detail={"query": request.query, "via": "rag_endpoint", "error": "timeout"},
        )
        raise HTTPException(
            status_code=504,
            detail="The document search took too long. Please try again.",
        ) from None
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
        ) from None

    audit_service.record_event(
        action="knowledge_search",
        status=audit_service.SUCCESS,
        user=user,
        detail={
            "query": request.query,
            "via": "rag_endpoint",
            "retrieved_count": result["retrieved_count"],
            "grounding": result["grounding"],
            "sources": [
                f"{source['source_path']}#p{source['page_number']}" for source in result["sources"]
            ],
        },
    )

    result["answer"] = mask_sensitive(result["answer"], user.permissions)
    return result
