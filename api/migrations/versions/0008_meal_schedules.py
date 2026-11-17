"""Meal schedules: which meals (breakfast, lunch, dinner) to plan on each day of the week.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # No row means the default, dinner every day, so existing users need nothing filled in.
    op.create_table(
        "meal_schedules",
        sa.Column("user_id", sa.String(), primary_key=True),
        sa.Column("days", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # Same as 0001: keep Supabase's Data API from exposing the table. The API bypasses RLS.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("alter table meal_schedules enable row level security")


def downgrade() -> None:
    op.drop_table("meal_schedules")
