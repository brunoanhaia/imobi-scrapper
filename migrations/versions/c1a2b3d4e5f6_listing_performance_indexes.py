"""Add listing indexes for the active-first-seen deck query and drop redundant ones.

Revision ID: c1a2b3d4e5f6
Revises: f9b6f6f1a020
Create Date: 2026-12-09
"""

from __future__ import annotations

from alembic import op

revision = "c1a2b3d4e5f6"
down_revision = "f9b6f6f1a020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the composite indexes used by the deck and drop redundant single-column ones."""
    op.create_index("ix_listing_active_first_seen", "listing", ["is_active", "first_seen_at"])
    op.create_index("ix_listing_active_neighborhood", "listing", ["is_active", "neighborhood"])
    op.create_index("ix_listing_active_price", "listing", ["is_active", "price"])
    op.drop_index("ix_listing_active", table_name="listing")
    op.drop_index("ix_listing_source_id", table_name="listing")


def downgrade() -> None:
    """Restore the previous indexes."""
    op.create_index("ix_listing_source_id", "listing", ["source_id"])
    op.create_index("ix_listing_active", "listing", ["is_active"])
    op.drop_index("ix_listing_active_price", table_name="listing")
    op.drop_index("ix_listing_active_neighborhood", table_name="listing")
    op.drop_index("ix_listing_active_first_seen", table_name="listing")
