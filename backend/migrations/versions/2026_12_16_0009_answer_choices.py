"""Keep per-agent times and the contact-details choice with each answer.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16

Both are nullable: answers stored before this have neither.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "app_answer_details",
        sa.Column("agent_ms", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "app_answer_details", sa.Column("contact_choice", sa.String(length=10), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("app_answer_details", "contact_choice")
    op.drop_column("app_answer_details", "agent_ms")
