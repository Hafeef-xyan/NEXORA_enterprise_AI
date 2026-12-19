"""Branch-level access: regions, access levels and branch assignments.

Seeds three regions over the ERP's branches (Kerala, South, West). A
user without an access row keeps the default level (ERP admins: Super
Admin; everyone else: Employee of their own branch), so no user row is
written here.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Region name -> ERP branch names. Branches missing from the database
# (an empty or different ERP) are skipped; an admin can fix regions
# later.
DEFAULT_REGIONS = {
    "Kerala": ("Kochi Main Branch", "Kozhikode Branch"),
    "South": ("Bengaluru Branch", "Chennai Branch", "Hyderabad Branch"),
    "West": ("Mumbai Branch",),
}


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "app_regions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "app_region_branches",
        sa.Column("region_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["region_id"], ["app_regions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("region_id", "branch_id"),
        sa.UniqueConstraint("branch_id"),
    )
    op.create_table(
        "app_user_access",
        sa.Column("user_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("level", sa.String(length=32), nullable=False),
        sa.Column("region_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "level IN ('super_admin', 'ceo', 'regional_manager', 'branch_manager', 'employee')",
            name="ck_app_user_access_level",
        ),
        sa.ForeignKeyConstraint(["region_id"], ["app_regions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "app_user_branches",
        sa.Column("user_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("branch_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.PrimaryKeyConstraint("user_id", "branch_id"),
    )

    conn = op.get_bind()
    has_branches = conn.execute(
        sa.text("SELECT to_regclass('public.branches') IS NOT NULL")
    ).scalar()
    for name, branches in DEFAULT_REGIONS.items():
        region_id = conn.execute(
            sa.text(
                "INSERT INTO app_regions (name, created_at) VALUES (:name, now()) RETURNING id"
            ),
            {"name": name},
        ).scalar_one()
        if has_branches:
            conn.execute(
                sa.text(
                    "INSERT INTO app_region_branches (region_id, branch_id) "
                    "SELECT :region_id, id FROM branches WHERE name = ANY(:names)"
                ),
                {"region_id": region_id, "names": list(branches)},
            )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("app_user_branches")
    op.drop_table("app_user_access")
    op.drop_table("app_region_branches")
    op.drop_table("app_regions")
