"""Which sales were recorded in NEXORA, by whom.

The sale itself is ordinary ERP rows (sales_orders, invoices, ...).
request_id is unique, so the same sale sent twice is recorded once.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_recorded_sales",
        sa.Column("sales_order_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("sales_order_id"),
        sa.UniqueConstraint("request_id", name="uq_app_recorded_sales_request"),
    )


def downgrade() -> None:
    op.drop_table("app_recorded_sales")
