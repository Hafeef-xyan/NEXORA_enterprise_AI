from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import require_permission
from app.api.schemas.auth import AuditActor, AuditEvent
from app.api.schemas.chat import FeedbackEntry
from app.auth.rbac import AUDIT_READ
from app.services import audit_service, feedback_service


router = APIRouter(prefix="/admin", tags=["Admin"])

# The audit log and ratings hold every user's questions and answers,
# with figures from every branch; the usage screen is built from them.
# So they need access to all branches as well as audit:read.
require_audit_read = require_permission(AUDIT_READ, all_branches=True)


@router.get(
    "/audit",
    response_model=list[AuditEvent],
    dependencies=[Depends(require_audit_read)],
)
def list_audit_events(
    user_id: str | None = None,
    action: str | None = None,
    status: str | None = None,
    since: datetime | None = None,
    resource: str | None = Query(
        default=None,
        description="What the event was about: a conversation id, a tool or a table.",
    ),
    request_id: str | None = Query(
        default=None,
        description="Only the events one API request wrote, such as a chat turn and its tool calls.",
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Audit log, newest first. Requires audit:read."""

    return audit_service.list_events(
        user_id=user_id,
        action=action,
        status=status,
        since=since,
        resource=resource,
        request_id=request_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/audit/users",
    response_model=list[AuditActor],
    dependencies=[Depends(require_audit_read)],
)
def list_audit_users():
    """Everyone with events in the audit log, most recently active
    first: the choices for the audit log's user filter."""

    return audit_service.list_actors()


@router.get(
    "/feedback",
    response_model=list[FeedbackEntry],
    dependencies=[Depends(require_audit_read)],
)
def list_feedback(
    rating: Literal["up", "down"] | None = None,
    since: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Users' ratings of answers, newest first. Requires audit:read.

    rating=down lists the answers users found wrong: candidates for
    the eval datasets.
    """

    return feedback_service.list_feedback(
        rating=rating, since=since, limit=limit, offset=offset
    )
