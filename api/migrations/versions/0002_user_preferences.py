"""Food preferences per Supabase user (allergies, diets, cuisines).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.String(), primary_key=True),
        sa.Column("allergies", sa.JSON(), nullable=False),
        sa.Column("custom_allergies", sa.JSON(), nullable=False),
        sa.Column("diets", sa.JSON(), nullable=False),
        sa.Column("cuisines", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # Same as 0001: keep Supabase's Data API from exposing the table. The API bypasses RLS.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("alter table user_preferences enable row level security")


def downgrade() -> None:
    op.drop_table("user_preferences")
