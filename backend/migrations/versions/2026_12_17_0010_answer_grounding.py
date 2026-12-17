"""Keep the grounding check with each answer.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-17

Nullable: older answers, and answers nothing was checked for, have none.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('app_answer_details', sa.Column('grounding', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('app_answer_details', 'grounding')
