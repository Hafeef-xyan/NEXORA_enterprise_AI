"""Keep per-agent times and the contact-details choice with each answer.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16

Both are nullable: answers stored before this have neither.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('app_answer_details', sa.Column('agent_ms', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('app_answer_details', sa.Column('contact_choice', sa.String(length=10), nullable=True))


def downgrade() -> None:
    op.drop_column('app_answer_details', 'contact_choice')
    op.drop_column('app_answer_details', 'agent_ms')
