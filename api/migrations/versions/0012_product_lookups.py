"""Open Food Facts answers per barcode, so a product is looked up once, not on every receipt.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_lookups",
        sa.Column("barcode", sa.String(), primary_key=True),
        sa.Column("product", sa.JSON(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )

    # Same as 0001: keep Supabase's Data API from exposing the table. The API bypasses RLS.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("alter table product_lookups enable row level security")


def downgrade() -> None:
    op.drop_table("product_lookups")
