"""Add the triage classification timestamp to triage rows."""

# Revision ID: f4a5b6c7d8e9
# Revises: c1a2b3d4e5f6
# Create Date: 2026-12-10

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f4a5b6c7d8e9"
down_revision = "c1a2b3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Store when the user classified a listing and backfill already-seen rows."""
    op.add_column(
        "triage", sa.Column("classified_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("update triage set classified_at = updated_at where seen = true")


def downgrade() -> None:
    """Drop the classification timestamp."""
    op.drop_column("triage", "classified_at")
