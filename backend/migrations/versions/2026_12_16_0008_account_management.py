"""Account management: single-use email links and outside identities.

- app_auth_links: password reset and invitation links (hash only).
- app_user_identities: a user's identity at an outside sign-in
  provider, for SSO later. Empty until a provider is added.
- app_user_credentials.password_hash becomes nullable, so an account
  can exist without a password (an identity-only sign-in).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "app_auth_links",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('password_reset', 'invite')",
            name="ck_app_auth_links_purpose",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(op.f("ix_app_auth_links_user_id"), "app_auth_links", ["user_id"], unique=False)

    op.create_table(
        "app_user_identities",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "subject", name="uq_app_user_identities_provider_subject"),
    )
    op.create_index(
        op.f("ix_app_user_identities_user_id"), "app_user_identities", ["user_id"], unique=False
    )

    op.alter_column(
        "app_user_credentials",
        "password_hash",
        existing_type=sa.String(length=255),
        nullable=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Accounts without a password cannot sign in without SSO anyway.
    op.execute("DELETE FROM app_user_credentials WHERE password_hash IS NULL")
    op.alter_column(
        "app_user_credentials",
        "password_hash",
        existing_type=sa.String(length=255),
        nullable=False,
    )
    op.drop_index(op.f("ix_app_user_identities_user_id"), table_name="app_user_identities")
    op.drop_table("app_user_identities")
    op.drop_index(op.f("ix_app_auth_links_user_id"), table_name="app_auth_links")
    op.drop_table("app_auth_links")
