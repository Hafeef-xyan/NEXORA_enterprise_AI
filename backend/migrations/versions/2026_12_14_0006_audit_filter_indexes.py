"""Indexes for the audit log's resource and request filters.

The admin console finds one conversation's, tool's or table's events
(resource) and every event one API request wrote (detail.request_id).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index('ix_app_audit_log_resource_created', 'app_audit_log', ['resource', 'created_at'], unique=False)
    op.create_index('ix_app_audit_log_request_id', 'app_audit_log', [sa.text("(detail ->> 'request_id')")], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_app_audit_log_request_id', table_name='app_audit_log')
    op.drop_index('ix_app_audit_log_resource_created', table_name='app_audit_log')
