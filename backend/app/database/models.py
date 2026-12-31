"""ORM models for tables owned by the NEXORA application.

The business tables (sales, inventory, ...) come from the ERP data and
are reflected in tables.py. Tables defined here belong to the app
itself and are created and changed by Alembic migrations
(backend/migrations): after editing a model, run
`alembic revision --autogenerate -m "..."` and review the result.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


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
    # While the last answer waits for the user to choose whether to see
    # contact details: how long that answer took so far. The resumed
    # turn adds it to its own time, so the saved duration is the whole
    # answer's. None when nothing is waiting.
    paused_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # And what wrote that answer (app.llm.versions): resuming runs no
    # model, and may happen after an update.
    paused_versions: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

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
    # NULL until a password is set (an account that signs in only
    # through an outside identity, app_user_identities).
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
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
        # The admin console's filters: one conversation, tool or table,
        # and every event one API request wrote.
        Index("ix_app_audit_log_resource_created", "resource", "created_at"),
        Index("ix_app_audit_log_request_id", text("(detail ->> 'request_id')")),
    )


class AuthSession(Base):
    """One sign-in: a login and every token refreshed from it.

    Access tokens carry the session id (sid) and are rejected once the
    session is revoked, so logout takes effect immediately instead of
    when the access token expires.
    """

    __tablename__ = "app_auth_sessions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    # Absolute end of the session, however often it is refreshed.
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # logout, logout_all, password_change, account_disabled, token_reuse
    revoke_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (Index("ix_app_auth_sessions_user", "user_id"),)


class RefreshToken(Base):
    """A refresh token. Only its SHA-256 hash is stored.

    Each token is used once: refreshing marks it used and issues the
    next one in the same session. A used token presented again means it
    was copied, so the whole session is revoked.
    """

    __tablename__ = "app_refresh_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("app_auth_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (Index("ix_app_refresh_tokens_session", "session_id"),)


class ChatFeedback(Base):
    """A user's rating of one answer.

    The question and answer are copied in when the rating is given, so
    a thumbs-down stays reviewable (and can become an eval case) even
    after the conversation is deleted.
    """

    __tablename__ = "app_chat_feedback"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    message_id: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    # 1 = helpful, -1 = not helpful
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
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
        # One rating per user per answer; rating again replaces it.
        UniqueConstraint("user_id", "message_id", name="uq_app_chat_feedback_user_message"),
        Index("ix_app_chat_feedback_rating_created", "rating", "created_at"),
    )


class AnswerDetails(Base):
    """How one stored answer was produced.

    The answer text lives in the LangGraph checkpoint; this row keeps
    what the live response showed alongside it (agents, their status,
    sources, duration), so a reopened conversation can show it again.
    Written when an answer finishes; answers from before this table
    existed have no row.
    """

    __tablename__ = "app_answer_details"

    # The answer's message id in the checkpoint (also the feedback target).
    message_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("app_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    strategy: Mapped[str] = mapped_column(String(20), nullable=False)
    agents: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    agent_status: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    # Public error text per failed agent, never the internal error.
    errors: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Milliseconds per agent. None on answers stored before 0009.
    agent_ms: Mapped[dict[str, int] | None] = mapped_column(JSONB, nullable=True)
    # The user's contact-details choice for an answer that paused for
    # it: "shown" or "hidden". None when the answer never asked.
    contact_choice: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # The grounding check of the answer's figures and citations
    # (AnswerGrounding). None when nothing was checked.
    grounding: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # The answer's Langfuse trace (app.core.tracing). None when tracing
    # was off.
    trace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # The release, prompts, models and settings that wrote it
    # (app.llm.versions). None
    # on answers stored before 0012.
    versions: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )

    __table_args__ = (Index("ix_app_answer_details_conversation", "conversation_id"),)


class Region(Base):
    """A named group of ERP branches, for Regional Managers.

    NEXORA owns regions: the ERP has none. A branch belongs to at most
    one region.
    """

    __tablename__ = "app_regions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )


class RegionBranch(Base):
    """One ERP branch (branches.id) in a region."""

    __tablename__ = "app_region_branches"

    region_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("app_regions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # ERP branches.id. Unique: a branch is in one region at most.
    branch_id: Mapped[int] = mapped_column(Integer, primary_key=True, unique=True)


class UserAccess(Base):
    """A user's access level (app/auth/branch_access.py).

    No row means the default: ERP admins are Super Admins, everyone
    else an Employee of their own department's branch.
    """

    __tablename__ = "app_user_access"

    # ERP users.id.
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    level: Mapped[str] = mapped_column(String(32), nullable=False)
    # Only for regional_manager.
    region_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("app_regions.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    # users.id of whoever set it; NULL from the command line.
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "level IN ('super_admin', 'ceo', 'regional_manager', 'branch_manager', 'employee')",
            name="ck_app_user_access_level",
        ),
    )


class UserBranch(Base):
    """A branch assigned to a Branch Manager or Employee."""

    __tablename__ = "app_user_branches"

    # ERP users.id and branches.id.
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    branch_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)


class AuthLink(Base):
    """A single-use link sent by email: password reset or invitation.

    Only the SHA-256 of the token is stored. A link is spent once used,
    and sending a new one for the same purpose cancels the earlier one.
    """

    __tablename__ = "app_auth_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # ERP users.id.
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # password_reset or invite.
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Set when used, or when a newer link replaced it.
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # users.id of the administrator who sent it; NULL when the user asked.
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "purpose IN ('password_reset', 'invite')",
            name="ck_app_auth_links_purpose",
        ),
    )


class UserIdentity(Base):
    """A user's identity at an outside sign-in provider (future SSO).

    provider is e.g. "entra" or "google"; subject is that provider's
    stable id for the person. No provider is configured yet.
    """

    __tablename__ = "app_user_identities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # ERP users.id.
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_app_user_identities_provider_subject"),
    )


class EmployeeDeparture(Base):
    """Someone who left, or will leave, the company (app/auth/departures.py).

    No row means the person works here. Bringing someone back deletes
    the row; the audit log keeps what happened.
    """

    __tablename__ = "app_employee_departures"

    # ERP users.id and employees.id.
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    employee_id: Mapped[int] = mapped_column(Integer, nullable=False)
    last_day: Mapped[date] = mapped_column(Date, nullable=False)
    # Set when HR ended access without waiting for the last day.
    access_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_by: Mapped[int] = mapped_column(Integer, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )

    __table_args__ = (UniqueConstraint("employee_id", name="uq_app_employee_departures_employee"),)


class DocumentUpload(Base):
    """A PDF an administrator uploaded in the app for document search.

    The file lives in knowledge_base/uploads/<folder>/; its chunks are in
    the vector table under source_path. Documents provisioned into the
    library (knowledge_base/raw) have no row here and can't be removed
    from the app.
    """

    __tablename__ = "app_document_uploads"

    # "uploads/<folder>/<file name>", as the chunks store it.
    source_path: Mapped[str] = mapped_column(String(500), primary_key=True)
    folder: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    pages: Mapped[int] = mapped_column(Integer, nullable=False)
    chunks: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(128), nullable=False)
    uploaded_by_name: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )


class DocumentIndexRun(Base):
    """One run of the document indexer (app.rag.ingestion.pipeline).

    Written by whatever ran it (the setup job, `documents sync`, the
    pipeline command), so the API can report the latest run as metrics
    even though it didn't run it. `retrieval` is the retrieval eval run
    right after, over the questions whose documents are indexed.
    """

    __tablename__ = "app_document_index_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # "ok", or "failed" when any document could not be indexed.
    outcome: Mapped[str] = mapped_column(String(10), nullable=False)
    # What the chunks were made with: a change re-embeds every document.
    embedding_model: Mapped[str] = mapped_column(String(200), nullable=False)
    chunker_version: Mapped[str] = mapped_column(String(100), nullable=False)
    # Documents by what happened to them: added, updated, unchanged,
    # removed, failed. Counts only; names are in the run's log.
    documents: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False)
    chunks_written: Mapped[int] = mapped_column(Integer, nullable=False)
    # The retrieval eval's summary, or None when it could not run.
    retrieval: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (Index("ix_app_document_index_runs_finished", "finished_at"),)


class RecordedSale(Base):
    """A sale entered in NEXORA: who recorded which order, and when.

    request_id is the client's name for the sale, so sending it twice
    records it once.
    """

    __tablename__ = "app_recorded_sales"

    sales_order_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    recorded_by: Mapped[int] = mapped_column(Integer, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # All three are set when the sale was cancelled.
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[int | None] = mapped_column(Integer)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (UniqueConstraint("request_id", name="uq_app_recorded_sales_request"),)


class SaleRefund(Base):
    """A refund of a recorded sale. The money and goods are ERP rows: a
    'returned' order with negative quantities and its credit note."""

    __tablename__ = "app_sale_refunds"

    return_order_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    sales_order_id: Mapped[int] = mapped_column(Integer, nullable=False)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    restocked: Mapped[bool] = mapped_column(Boolean, nullable=False)
    refunded_by: Mapped[int] = mapped_column(Integer, nullable=False)
    refunded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("request_id", name="uq_app_sale_refunds_request"),
        Index("ix_app_sale_refunds_sales_order_id", "sales_order_id"),
    )
