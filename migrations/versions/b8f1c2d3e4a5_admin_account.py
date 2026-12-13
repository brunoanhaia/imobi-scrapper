"""Add the first-run administrator account.

Revision ID: b8f1c2d3e4a5
Revises: f4a5b6c7d8e9
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b8f1c2d3e4a5"
down_revision = "f4a5b6c7d8e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Store the hashed administrator credentials created by the setup screen."""
    op.create_table(
        "admin_account",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(length=64), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    """Drop the administrator account table."""
    op.drop_table("admin_account")
