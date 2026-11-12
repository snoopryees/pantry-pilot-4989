"""How often each user shops: every 1 to 4 weeks on their usual day.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # shopping_settings already has RLS enabled (0004), and new columns are covered by it.
    # Existing rows keep shopping weekly.
    op.add_column(
        "shopping_settings",
        sa.Column("shopping_every_weeks", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("shopping_settings", "shopping_every_weeks")
