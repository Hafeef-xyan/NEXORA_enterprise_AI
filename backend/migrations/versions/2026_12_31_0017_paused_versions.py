"""What wrote an answer that waits for the contact-details choice.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("app_conversations", sa.Column("paused_versions", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("app_conversations", "paused_versions")
