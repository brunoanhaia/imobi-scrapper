"""Add the listing deactivation reason used by the link checks.

Revision ID: c1d2e3f4a5b6
Revises: b8c9d0e1f2a3
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c1d2e3f4a5b6"
down_revision = "b8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Record why a listing was deactivated (for example ``http_gone``)."""
    op.add_column(
        "listing",
        sa.Column("deactivated_reason", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    """Drop the deactivation reason."""
    op.drop_column("listing", "deactivated_reason")
