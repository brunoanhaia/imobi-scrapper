"""Add the singleton application settings table.

Revision ID: d8f7e6c5b4a3
Revises: e3f4a5b6c7d8
Create Date: 2026-12-20
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "d8f7e6c5b4a3"
down_revision = "e3f4a5b6c7d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the preferences row with login required by default."""
    op.create_table(
        "app_setting",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("require_login", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    table = sa.table(
        "app_setting",
        sa.column("id", sa.Integer()),
        sa.column("require_login", sa.Boolean()),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        table,
        [{"id": 1, "require_login": True, "updated_at": datetime.now(UTC)}],
    )


def downgrade() -> None:
    """Drop the application preferences table."""
    op.drop_table("app_setting")
