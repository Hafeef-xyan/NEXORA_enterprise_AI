"""ORM models for tables owned by the NEXORA application.

The business tables (sales, inventory, ...) come from the ERP data and
are reflected in tables.py. Tables defined here belong to the app
itself. They are created at startup for now; schema migrations
(Alembic) come with the hardening step.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Conversation(Base):
    """One chat conversation. Its id is the LangGraph thread_id.

    The messages themselves live in the LangGraph checkpoint tables;
    this table records who owns each conversation and lets the API
    list them.
    """

    __tablename__ = "app_conversations"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )

    __table_args__ = (
        Index(
            "ix_app_conversations_user_updated",
            "user_id",
            "updated_at",
        ),
    )


def create_app_tables() -> None:
    """Create the app-owned tables if they do not exist."""

    from app.database.connection import engine

    Base.metadata.create_all(
        bind=engine,
        tables=[Conversation.__table__],
    )
