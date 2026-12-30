"""Employees who left, and one email and username per person.

- app_employee_departures: the last working day HR recorded. No row
  means the person works here. The ERP's own rows are never deleted:
  payroll and attendance refer to them.
- Unique, case-insensitive emails and usernames on the ERP users table.
  Sign-in and password reset refuse a login two people share, and HR
  can now add people. Stops with a clear message if the data already
  has duplicates.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UNIQUE = (("email", "uq_users_email_lower"), ("username", "uq_users_username_lower"))


def upgrade() -> None:
    op.create_table(
        "app_employee_departures",
        sa.Column("user_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column("access_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("employee_id", name="uq_app_employee_departures_employee"),
    )

    # The ERP owns this table, so it may not exist yet (offline SQL, or
    # migrations run on an empty database).
    connection = op.get_bind()
    if not sa.inspect(connection).has_table("users"):
        return
    for column, index in _UNIQUE:
        shared = connection.execute(
            sa.text(
                f"SELECT count(*) FROM (SELECT 1 FROM users GROUP BY lower({column})"  # noqa: S608
                " HAVING count(*) > 1) AS d"
            )
        ).scalar()
        if shared:
            raise RuntimeError(
                f"{shared} {column} value(s) in the users table belong to more than one person. "
                f"Give each person their own {column}, then run the migration again."
            )
        op.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {index} ON users (lower({column}))")


def downgrade() -> None:
    for _, index in _UNIQUE:
        op.execute(f"DROP INDEX IF EXISTS {index}")
    op.drop_table("app_employee_departures")
