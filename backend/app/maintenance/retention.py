"""Delete what NEXORA no longer needs to keep.

Each kind of record has its own *_RETENTION_DAYS setting (0 keeps it
for good). The maintenance service runs this once a day; run it by hand
with `python -m app.cli.maintenance cleanup [--dry-run]`.

Conversations go the way the app deletes one: their messages in the
LangGraph checkpoint tables first, then the row (its answer details go
with it). The newest document index run is always kept: the dashboards
and alerts compare against it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Select, and_, delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import (
    AuditLog,
    AuthLink,
    AuthSession,
    ChatFeedback,
    Conversation,
    DocumentIndexRun,
)

logger = logging.getLogger(__name__)

# Rows deleted per statement, so one cleanup never holds long locks.
BATCH = 1000
# Langfuse traces looked up per run, at most (the rest go next time).
MAX_TRACES_PER_RUN = 20_000


@dataclass
class CleanupResult:
    deleted: dict[str, int] = field(default_factory=dict)
    dry_run: bool = False

    @property
    def total(self) -> int:
        return sum(self.deleted.values())


def cutoff(days: int, now: datetime) -> datetime | None:
    """The oldest time still kept, or None when everything is kept."""

    return now - timedelta(days=days) if days > 0 else None


def _delete_batched(db: Session, model: Any, condition: Any, dry_run: bool) -> int:
    """Delete rows matching condition, BATCH at a time, by primary key."""

    key = model.__mapper__.primary_key[0]
    if dry_run:
        return int(db.scalar(select(func.count()).select_from(model).where(condition)) or 0)
    total = 0
    while True:
        ids = list(db.scalars(select(key).where(condition).limit(BATCH)))
        if not ids:
            # End the read transaction: an open one would hold up DDL
            # (CREATE INDEX CONCURRENTLY waits for every transaction).
            db.rollback()
            return total
        db.execute(delete(model).where(key.in_(ids)))
        db.commit()
        total += len(ids)


def _table_rules(now: datetime) -> list[tuple[str, Any, Any]]:
    """(kind, model, condition) for the rows that only need a DELETE."""

    rules: list[tuple[str, Any, Any]] = []

    if (limit := cutoff(settings.AUDIT_RETENTION_DAYS, now)) is not None:
        rules.append(("audit_events", AuditLog, AuditLog.created_at < limit))

    if (limit := cutoff(settings.AUTH_SESSION_RETENTION_DAYS, now)) is not None:
        # Over: expired, or revoked (sign-out, password change). Their
        # refresh tokens go with them (ON DELETE CASCADE).
        rules.append(
            (
                "auth_sessions",
                AuthSession,
                or_(
                    AuthSession.expires_at < limit,
                    and_(AuthSession.revoked_at.is_not(None), AuthSession.revoked_at < limit),
                ),
            )
        )

    if (limit := cutoff(settings.AUTH_LINK_RETENTION_DAYS, now)) is not None:
        rules.append(
            (
                "auth_links",
                AuthLink,
                or_(
                    AuthLink.expires_at < limit,
                    and_(AuthLink.used_at.is_not(None), AuthLink.used_at < limit),
                ),
            )
        )

    if (limit := cutoff(settings.FEEDBACK_RETENTION_DAYS, now)) is not None:
        rules.append(("feedback", ChatFeedback, ChatFeedback.created_at < limit))

    if (limit := cutoff(settings.DOCUMENT_INDEX_RUN_RETENTION_DAYS, now)) is not None:
        newest = select(func.max(DocumentIndexRun.id)).scalar_subquery()
        rules.append(
            (
                "document_index_runs",
                DocumentIndexRun,
                and_(DocumentIndexRun.finished_at < limit, DocumentIndexRun.id != newest),
            )
        )

    return rules


def old_conversations(now: datetime) -> Select[tuple[str]] | None:
    limit = cutoff(settings.CONVERSATION_RETENTION_DAYS, now)
    if limit is None:
        return None
    return select(Conversation.id).where(Conversation.updated_at < limit)


def delete_conversations(
    db: Session,
    query: Select[tuple[str]],
    delete_thread: Callable[[str], None],
    dry_run: bool,
) -> int:
    if dry_run:
        return int(db.scalar(select(func.count()).select_from(query.subquery())) or 0)
    total = 0
    while True:
        ids = list(db.scalars(query.limit(BATCH)))
        if not ids:
            db.rollback()
            return total
        for conversation_id in ids:
            # Messages first: a row without its messages is harmless and
            # is retried next time; messages without a row are orphans.
            delete_thread(conversation_id)
        db.execute(delete(Conversation).where(Conversation.id.in_(ids)))
        db.commit()
        total += len(ids)


def _checkpoint_deleter() -> tuple[Callable[[str], None], Callable[[], None]]:
    """The saver's delete_thread, without creating or migrating its tables:
    that is the API's job. Running the saver's migrations here too could
    wait on this process's own transactions (CREATE INDEX CONCURRENTLY)."""
    from app.orchestration.checkpointer import create_checkpointer

    saver, pool = create_checkpointer(setup=False)
    return saver.delete_thread, pool.close


def old_trace_ids(client: Any, before: datetime, limit: int = MAX_TRACES_PER_RUN) -> list[str]:
    """Traces started before `before`, found by their first step."""

    trace_ids: list[str] = []
    cursor: str | None = None
    while len(trace_ids) < limit:
        page = client.api.observations.get_many(
            is_root_observation=True,
            to_start_time=before,
            fields="core",
            limit=100,
            cursor=cursor,
        )
        trace_ids.extend(o.trace_id for o in page.data if o.trace_id)
        cursor = page.meta.cursor
        if not page.data or not cursor:
            break
    return list(dict.fromkeys(trace_ids))[:limit]


def delete_traces(client: Any, trace_ids: Iterable[str]) -> int:
    ids = list(trace_ids)
    for start in range(0, len(ids), 100):
        client.api.trace.delete_multiple(trace_ids=ids[start : start + 100])
    return len(ids)


def _langfuse_traces(now: datetime, dry_run: bool) -> int | None:
    limit = cutoff(settings.LANGFUSE_TRACE_RETENTION_DAYS, now)
    if limit is None or not settings.LANGFUSE_ENABLED:
        return None
    from app.core.tracing import configure_tracing, get_langfuse

    if get_langfuse() is None:
        configure_tracing()
    client = get_langfuse()
    if client is None:
        return None
    ids = old_trace_ids(client, limit)
    return len(ids) if dry_run else delete_traces(client, ids)


def run_cleanup(
    now: datetime | None = None,
    dry_run: bool = False,
    delete_thread: Callable[[str], None] | None = None,
) -> CleanupResult:
    """Apply every retention rule. Each kind is independent: one that
    fails is logged and the others still run; the error is raised at
    the end so the run is reported as failed."""

    now = now or datetime.now(UTC)
    result = CleanupResult(dry_run=dry_run)
    errors: list[str] = []

    with SessionLocal() as db:
        for kind, model, condition in _table_rules(now):
            try:
                result.deleted[kind] = _delete_batched(db, model, condition, dry_run)
            except Exception:
                db.rollback()
                logger.exception("Cleanup of %s failed", kind)
                errors.append(kind)

        query = old_conversations(now)
        if query is not None:
            close: Callable[[], None] = lambda: None  # noqa: E731
            try:
                if delete_thread is None and not dry_run:
                    # No transaction of ours may be open while it connects.
                    db.rollback()
                    delete_thread, close = _checkpoint_deleter()
                result.deleted["conversations"] = delete_conversations(
                    db, query, delete_thread or (lambda _id: None), dry_run
                )
            except Exception:
                db.rollback()
                logger.exception("Cleanup of conversations failed")
                errors.append("conversations")
            finally:
                close()

    try:
        traces = _langfuse_traces(now, dry_run)
        if traces is not None:
            result.deleted["langfuse_traces"] = traces
    except Exception:
        logger.exception("Cleanup of Langfuse traces failed")
        errors.append("langfuse_traces")

    if errors:
        raise CleanupError(errors, result)
    return result


class CleanupError(RuntimeError):
    def __init__(self, kinds: list[str], result: CleanupResult):
        super().__init__(f"Cleanup failed for: {', '.join(kinds)}")
        self.kinds = kinds
        self.result = result
