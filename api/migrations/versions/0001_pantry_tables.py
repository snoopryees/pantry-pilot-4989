"""Pantry tables, owned per Supabase user.

Revision ID: 0001
Revises:
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# alembic_version is Alembic's own bookkeeping table, also in the public schema.
TABLES = ("pantry_items", "item_logs", "alembic_version")


def upgrade() -> None:
    op.create_table(
        "pantry_items",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("storage", sa.String(), nullable=False),
        sa.Column("best_before", sa.Date(), nullable=True),
        sa.Column("note", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("upc", sa.String(), nullable=True),
        sa.Column("purchased_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("thawed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_pantry_items_user_id", "pantry_items", ["user_id"])

    op.create_table(
        "item_logs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("item_id", sa.String(), sa.ForeignKey("pantry_items.id"), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("logged_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_item_logs_item_id", "item_logs", ["item_id"])

    # Supabase exposes the public schema through its Data API to anyone with the publishable key.
    # RLS with no policies blocks that. The API connects as `postgres`, which bypasses RLS.
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f"alter table {table} enable row level security")


def downgrade() -> None:
    op.drop_index("ix_item_logs_item_id", table_name="item_logs")
    op.drop_table("item_logs")
    op.drop_index("ix_pantry_items_user_id", table_name="pantry_items")
    op.drop_table("pantry_items")
