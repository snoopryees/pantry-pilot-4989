"""Let thawed items be refrozen without restarting their dates.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # pantry_items already has RLS enabled (0001), and new columns are covered by it.
    op.add_column("pantry_items", sa.Column("frozen_on", sa.Date(), nullable=True))
    op.add_column("pantry_items", sa.Column("thawed_days_left", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("pantry_items", "thawed_days_left")
    op.drop_column("pantry_items", "frozen_on")
