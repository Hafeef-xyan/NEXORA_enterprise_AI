"""Keep each answer's Langfuse trace and its prompt and model versions.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-19

Both nullable: older answers, and answers given with tracing off, have
no trace; answers from before this revision have no versions.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("app_answer_details", sa.Column("trace_id", sa.String(32), nullable=True))
    op.add_column(
        "app_answer_details",
        sa.Column("versions", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("app_answer_details", "versions")
    op.drop_column("app_answer_details", "trace_id")
