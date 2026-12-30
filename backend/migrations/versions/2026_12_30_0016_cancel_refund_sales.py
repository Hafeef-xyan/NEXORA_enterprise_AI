"""Cancelled and refunded sales: who, when and why.

The ERP side needs no change: a cancelled order has the status the ERP
already uses, and a refund is a 'returned' order with negative
quantities and a credit note.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("app_recorded_sales", sa.Column("cancelled_at", sa.DateTime(timezone=True)))
    op.add_column("app_recorded_sales", sa.Column("cancelled_by", sa.Integer()))
    op.add_column("app_recorded_sales", sa.Column("cancel_reason", sa.String(200)))
    op.create_table(
        "app_sale_refunds",
        sa.Column("return_order_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("sales_order_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("restocked", sa.Boolean(), nullable=False),
        sa.Column("refunded_by", sa.Integer(), nullable=False),
        sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("return_order_id"),
        sa.UniqueConstraint("request_id", name="uq_app_sale_refunds_request"),
    )
    op.create_index("ix_app_sale_refunds_sales_order_id", "app_sale_refunds", ["sales_order_id"])


def downgrade() -> None:
    op.drop_table("app_sale_refunds")
    op.drop_column("app_recorded_sales", "cancel_reason")
    op.drop_column("app_recorded_sales", "cancelled_by")
    op.drop_column("app_recorded_sales", "cancelled_at")
