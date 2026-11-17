"""How much of each pantry item is left: a quantity and its unit (g, ml or count).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # pantry_items already has RLS enabled (0001), and new columns are covered by it.
    # Existing items have no amount tracked (both null).
    op.add_column("pantry_items", sa.Column("quantity", sa.Float(), nullable=True))
    op.add_column("pantry_items", sa.Column("unit", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("pantry_items", "unit")
    op.drop_column("pantry_items", "quantity")
