"""Write and read the audit log (app_audit_log).

Audit writes never break the request they describe: a failed write
is logged and swallowed. Detail values are trimmed so one event
cannot store a huge payload.
"""

import asyncio
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import func, select

from app.auth.context import UserContext
from app.core.logging import current_request_id
from app.core.metrics import AUDIT_EVENTS
from app.database.connection import SessionLocal
from app.database.models import AuditLog

logger = logging.getLogger(__name__)

MAX_DETAIL_STRING = 1000

SUCCESS = "success"
FAILURE = "failure"
DENIED = "denied"
# Allowed, but worth an administrator's attention.
FLAGGED = "flagged"


def _trim(value: Any) -> Any:
    if isinstance(value, str):
        if len(value) > MAX_DETAIL_STRING:
            return value[:MAX_DETAIL_STRING] + "..."
        return value

    if isinstance(value, dict):
        return {str(key): _trim(item) for key, item in value.items()}

    if isinstance(value, (list, tuple, set)):
        return [_trim(item) for item in value]

    if value is None or isinstance(value, (bool, int, float)):
        return value

    return _trim(str(value))


def record_event(
    action: str,
    status: str,
    user: UserContext | dict[str, Any] | None = None,
    resource: str | None = None,
    detail: dict[str, Any] | None = None,
    ip_address: str | None = None,
    username: str | None = None,
) -> None:
    """Insert one audit row. Blocking; use audit_event from async code."""

    AUDIT_EVENTS.labels(action, status).inc()

    if isinstance(user, UserContext):
        user = user.to_claims()

    user = user or {}

    detail = dict(detail or {})
    # Links the audit row to the request's log lines (and trace).
    request_id = current_request_id()
    if request_id:
        detail.setdefault("request_id", request_id)

    try:
        with SessionLocal() as db:
            db.add(
                AuditLog(
                    user_id=user.get("user_id") or None,
                    username=user.get("username") or username,
                    role=user.get("role") or None,
                    action=action,
                    resource=resource,
                    status=status,
                    ip_address=ip_address,
                    detail=_trim(detail),
                )
            )
            db.commit()
    except Exception:
        logger.exception("Could not write audit event %s", action)


async def audit_event(*args: Any, **kwargs: Any) -> None:
    """Async wrapper around record_event."""

    await asyncio.to_thread(record_event, *args, **kwargs)


def list_actors(limit: int = 500) -> list[dict[str, Any]]:
    """Everyone who appears in the audit log, most recently active
    first, for the screen's user filter."""

    latest = AuditLog.created_at
    query = (
        select(AuditLog.user_id, AuditLog.username, func.max(latest).label("last_seen"))
        .where(AuditLog.user_id.is_not(None))
        .group_by(AuditLog.user_id, AuditLog.username)
        .order_by(func.max(latest).desc())
        .limit(limit)
    )
    with SessionLocal() as db:
        rows = db.execute(query).all()

    seen: dict[str, dict[str, Any]] = {}
    for row in rows:
        # A renamed user appears once, under their latest username.
        seen.setdefault(
            row.user_id,
            {"user_id": row.user_id, "username": row.username, "last_seen": row.last_seen},
        )
    return list(seen.values())


def list_events(
    user_id: str | None = None,
    action: str | None = None,
    status: str | None = None,
    since: datetime | None = None,
    resource: str | None = None,
    request_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Newest first, with optional filters.

    request_id finds every event one API request wrote: a chat turn,
    its tool calls and document searches share it.
    """

    query = select(AuditLog)

    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    if action:
        query = query.where(AuditLog.action == action)
    if status:
        query = query.where(AuditLog.status == status)
    if since:
        query = query.where(AuditLog.created_at >= since)
    if resource:
        query = query.where(AuditLog.resource == resource)
    if request_id:
        query = query.where(AuditLog.detail["request_id"].astext == request_id)

    query = (
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)
    )

    with SessionLocal() as db:
        return [event_dict(row) for row in db.scalars(query).all()]


def event_dict(row: AuditLog) -> dict[str, Any]:
    """One audit row the way the admin API returns it."""

    return {
        "id": row.id,
        "created_at": row.created_at,
        "user_id": row.user_id,
        "username": row.username,
        "role": row.role,
        "action": row.action,
        "resource": row.resource,
        "status": row.status,
        "ip_address": row.ip_address,
        "detail": row.detail,
    }
