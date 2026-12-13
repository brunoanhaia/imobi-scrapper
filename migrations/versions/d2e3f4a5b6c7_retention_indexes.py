"""Index the retention timestamps used by ``imovel prune``.

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b6
Create Date: 2026-12-13
"""

from __future__ import annotations

from alembic import op

revision = "d2e3f4a5b6c7"
down_revision = "c1d2e3f4a5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add the indexes for the run and price-history retention cutoffs."""
    op.create_index("ix_run_started_at", "run", ["started_at"], unique=False)
    op.create_index("ix_price_history_seen_at", "price_history", ["seen_at"], unique=False)


def downgrade() -> None:
    """Drop the retention indexes."""
    op.drop_index("ix_price_history_seen_at", table_name="price_history")
    op.drop_index("ix_run_started_at", table_name="run")
