"""ORM models for tables owned by the NEXORA application.

The business tables (sales, inventory, ...) come from the ERP data and
are reflected in tables.py. Tables defined here belong to the app
itself. They are created at startup for now; schema migrations
(Alembic) come with the hardening step.
"""

import uuid
from datetime import datetime, timezone

from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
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


class UserCredential(Base):
    """Login credentials for one ERP user (users.id).

    The ERP users table stays the source of identity, role and
    department. Its password_hash column is ERP seed data (unsalted
    MD5) and is never used for login. NEXORA keeps its own Argon2
    hashes here, so a user can sign in only after an administrator
    sets a password for them.
    """

    __tablename__ = "app_user_credentials"

    # users.id of the ERP user. Not auto-generated.
    user_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=False,
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    failed_login_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Tokens issued before this moment are rejected, so changing a
    # password signs the user out everywhere.
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )


class AuditLog(Base):
    """Append-only record of security-relevant events.

    Examples: logins, chat turns, every data tool call, denied access
    and raw table reads. Rows are only ever inserted.
    """

    __tablename__ = "app_audit_log"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # success, failure or denied
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    __table_args__ = (
        Index("ix_app_audit_log_created", "created_at"),
        Index("ix_app_audit_log_user_created", "user_id", "created_at"),
        Index("ix_app_audit_log_action_created", "action", "created_at"),
    )


def create_app_tables() -> None:
    """Create the app-owned tables if they do not exist."""

    from app.database.connection import engine

    Base.metadata.create_all(
        bind=engine,
        tables=[
            Conversation.__table__,
            UserCredential.__table__,
            AuditLog.__table__,
        ],
    )
