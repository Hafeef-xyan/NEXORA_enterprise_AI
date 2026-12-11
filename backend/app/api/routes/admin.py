from datetime import datetime

from fastapi import APIRouter, Depends, Query

from app.api.deps import require_permission
from app.api.schemas.auth import AuditEvent
from app.auth.rbac import AUDIT_READ
from app.services import audit_service


router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get(
    "/audit",
    response_model=list[AuditEvent],
    dependencies=[Depends(require_permission(AUDIT_READ))],
)
def list_audit_events(
    user_id: str | None = None,
    action: str | None = None,
    status: str | None = None,
    since: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Audit log, newest first. Requires audit:read."""

    return audit_service.list_events(
        user_id=user_id,
        action=action,
        status=status,
        since=since,
        limit=limit,
        offset=offset,
    )
