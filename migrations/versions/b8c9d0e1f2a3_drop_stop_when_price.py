"""Drop the unused stop_when_price_exceeds criteria column.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Remove the flag that the pipeline never implemented."""
    op.drop_column("criteria", "stop_when_price_exceeds")


def downgrade() -> None:
    """Restore the legacy column for older code paths."""
    op.add_column(
        "criteria",
        sa.Column(
            "stop_when_price_exceeds",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
