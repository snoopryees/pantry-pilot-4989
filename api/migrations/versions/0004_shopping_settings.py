"""How each Supabase user shops (usual weekday, date override, last trip), for the grocery list
and meal prep.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shopping_settings",
        sa.Column("user_id", sa.String(), primary_key=True),
        sa.Column("shopping_weekday", sa.Integer(), nullable=True),
        sa.Column("shopping_on", sa.Date(), nullable=True),
        sa.Column("shopping_on_saved", sa.Date(), nullable=True),
        sa.Column("last_shopped_on", sa.Date(), nullable=True),
        sa.Column("plan_with_groceries", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # Same as 0001: keep Supabase's Data API from exposing the table. The API bypasses RLS.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("alter table shopping_settings enable row level security")


def downgrade() -> None:
    op.drop_table("shopping_settings")
