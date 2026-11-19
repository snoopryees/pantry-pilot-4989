"""Receipt photos read in the background, waiting for Review receipt (the photo isn't stored).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "receipt_scans",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_receipt_scans_user_id", "receipt_scans", ["user_id"])

    # Same as 0001: keep Supabase's Data API from exposing the table. The API bypasses RLS.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("alter table receipt_scans enable row level security")


def downgrade() -> None:
    op.drop_index("ix_receipt_scans_user_id", table_name="receipt_scans")
    op.drop_table("receipt_scans")
