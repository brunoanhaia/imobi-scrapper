"""Separate sweep scheduling from conclusive link freshness."""

import sqlalchemy as sa
from alembic import op

revision = "e3f4a5b6c7d8"
down_revision = "d2e3f4a5b6c7"


def upgrade() -> None:
    """Track the last sweep attempt, including transient failures."""
    op.add_column("listing", sa.Column("link_attempted_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    """Remove attempt scheduling metadata."""
    op.drop_column("listing", "link_attempted_at")
