"""Baseline: the app-owned tables.

app_conversations, app_user_credentials and app_audit_log, as they
were created by Base.metadata.create_all before Alembic. A database
created that way is brought under Alembic with `alembic stamp 0001`.

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "app_audit_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=True),
        sa.Column("username", sa.String(length=255), nullable=True),
        sa.Column("role", sa.String(length=64), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_app_audit_log_action_created", "app_audit_log", ["action", "created_at"], unique=False
    )
    op.create_index("ix_app_audit_log_created", "app_audit_log", ["created_at"], unique=False)
    op.create_index(
        "ix_app_audit_log_user_created", "app_audit_log", ["user_id", "created_at"], unique=False
    )
    op.create_table(
        "app_conversations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_app_conversations_user_updated",
        "app_conversations",
        ["user_id", "updated_at"],
        unique=False,
    )
    op.create_table(
        "app_user_credentials",
        sa.Column("user_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("failed_login_count", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("app_user_credentials")
    op.drop_index("ix_app_conversations_user_updated", table_name="app_conversations")
    op.drop_table("app_conversations")
    op.drop_index("ix_app_audit_log_user_created", table_name="app_audit_log")
    op.drop_index("ix_app_audit_log_created", table_name="app_audit_log")
    op.drop_index("ix_app_audit_log_action_created", table_name="app_audit_log")
    op.drop_table("app_audit_log")
