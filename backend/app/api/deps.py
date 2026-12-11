"""Shared FastAPI dependencies."""

from fastapi import HTTPException, Request

from app.core.config import settings
from app.services.chat_service import ChatService, UserContext


def get_current_user() -> UserContext:
    """Return the caller's trusted identity.

    TEMPORARY: until JWT authentication is added (roadmap step 4), every
    request runs as one configured development user. Endpoints already
    depend on this function, so adding real authentication only means
    replacing its body.
    """

    return UserContext(
        user_id=settings.DEV_USER_ID,
        role=settings.DEV_USER_ROLE,
        permissions=list(settings.DEV_USER_PERMISSIONS),
    )


def get_chat_service(request: Request) -> ChatService:
    """Return the chat service built at startup."""

    service = getattr(request.app.state, "chat_service", None)

    if service is None:
        raise HTTPException(
            status_code=503,
            detail="The chat service is not available.",
        )

    return service
