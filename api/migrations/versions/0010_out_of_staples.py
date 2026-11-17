"""Kitchen basics (salt, pepper, sugar, water) each user has run out of.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # shopping_settings already has RLS enabled (0004), and new columns are covered by it.
    # Existing users have every basic.
    op.add_column(
        "shopping_settings",
        sa.Column("out_of_staples", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("shopping_settings", "out_of_staples")
