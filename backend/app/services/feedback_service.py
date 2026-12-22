"""Store and list users' ratings of answers.

Thumbs-down answers are the most useful test cases there are: real
questions the system got wrong. Administrators list them with
GET /admin/feedback?rating=down and add the good ones to the eval
datasets (evaluation/datasets/).
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import AnswerDetails, ChatFeedback

RATINGS = {"up": 1, "down": -1}


def save_feedback(
    *,
    user_id: str,
    conversation_id: str,
    message_id: str,
    rating: str,
    comment: str | None,
    question: str,
    answer: str,
) -> None:
    """Insert, or replace the user's earlier rating of the same answer."""

    now = datetime.now(UTC)
    values = {
        "user_id": user_id,
        "conversation_id": conversation_id,
        "message_id": message_id,
        "rating": RATINGS[rating],
        "comment": comment,
        "question": question,
        "answer": answer,
        "created_at": now,
        "updated_at": now,
    }
    statement = insert(ChatFeedback).values(**values)
    statement = statement.on_conflict_do_update(
        constraint="uq_app_chat_feedback_user_message",
        set_={"rating": values["rating"], "comment": comment, "updated_at": now},
    )

    with SessionLocal() as db:
        db.execute(statement)
        db.commit()


def trace_url(trace_id: str | None) -> str | None:
    """The answer's trace in the Langfuse web UI, or None."""

    if not trace_id or not settings.LANGFUSE_UI_URL:
        return None
    base = settings.LANGFUSE_UI_URL.rstrip("/")
    return f"{base}/project/{settings.LANGFUSE_PROJECT_ID}/traces/{trace_id}"


def answer_trace_id(message_id: str) -> str | None:
    """The Langfuse trace of a stored answer, if it was traced."""

    with SessionLocal() as db:
        return db.scalar(
            select(AnswerDetails.trace_id).where(AnswerDetails.message_id == message_id)
        )


def list_feedback(
    rating: str | None = None,
    since: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    query = (
        select(ChatFeedback, AnswerDetails.trace_id, AnswerDetails.versions)
        .outerjoin(AnswerDetails, AnswerDetails.message_id == ChatFeedback.message_id)
        .order_by(ChatFeedback.updated_at.desc())
    )
    if rating:
        query = query.where(ChatFeedback.rating == RATINGS[rating])
    if since:
        query = query.where(ChatFeedback.updated_at >= since)

    with SessionLocal() as db:
        rows = db.execute(query.limit(limit).offset(offset)).all()

    return [
        {
            "id": row.id,
            "rating": "up" if row.rating > 0 else "down",
            "comment": row.comment,
            "question": row.question,
            "answer": row.answer,
            "user_id": row.user_id,
            "conversation_id": row.conversation_id,
            "message_id": row.message_id,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
            # How the answer was made, to compare versions in a review.
            "versions": versions,
            "trace_url": trace_url(trace_id),
        }
        for row, trace_id, versions in rows
    ]
