"""Haul photos kept for training the grocery detector, and who turned sharing them off.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_photos",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("labels", sa.JSON(), nullable=False),
        sa.Column("detected", sa.JSON(), nullable=False),
        sa.Column("roboflow_id", sa.String(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_training_photos_user_id", "training_photos", ["user_id"])
    op.create_table(
        "training_opt_outs",
        sa.Column("user_id", sa.String(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # Same as 0001: keep Supabase's Data API from exposing the tables. The API bypasses RLS.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("alter table training_photos enable row level security")
        op.execute("alter table training_opt_outs enable row level security")


def downgrade() -> None:
    op.drop_table("training_opt_outs")
    op.drop_index("ix_training_photos_user_id", table_name="training_photos")
    op.drop_table("training_photos")
