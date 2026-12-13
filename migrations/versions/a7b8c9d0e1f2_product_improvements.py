"""Add product-improvement tables and columns.

Revision ID: a7b8c9d0e1f2
Revises: f4a5b6c7d8e9
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "b8f1c2d3e4a5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add additive tables/columns used by the triage and notification features."""
    op.add_column("listing", sa.Column("group_key_override", sa.String(length=64), nullable=True))
    op.add_column(
        "listing", sa.Column("group_key_override_reason", sa.String(length=200), nullable=True)
    )
    op.create_index(
        op.f("ix_listing_group_key_override"), "listing", ["group_key_override"], unique=False
    )
    op.add_column("triage_event", sa.Column("batch_id", sa.String(length=32), nullable=True))
    op.create_index(op.f("ix_triage_event_batch_id"), "triage_event", ["batch_id"], unique=False)

    op.create_table(
        "saved_filter",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "digest_run",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_digest_run_created_at"), "digest_run", ["created_at"], unique=False)

    op.create_table(
        "notification_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("telegram_enabled", sa.Boolean(), nullable=False),
        sa.Column("telegram_chat_id", sa.String(length=64), nullable=True),
        sa.Column("telegram_token_ciphertext", sa.Text(), nullable=True),
        sa.Column("telegram_token_hint", sa.String(length=8), nullable=True),
        sa.Column("digest_hour", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_test_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_ok", sa.Boolean(), nullable=True),
        sa.Column("last_test_error", sa.String(length=200), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Drop the additive tables/columns."""
    op.drop_table("notification_settings")
    op.drop_index(op.f("ix_digest_run_created_at"), table_name="digest_run")
    op.drop_table("digest_run")
    op.drop_table("saved_filter")
    op.drop_index(op.f("ix_triage_event_batch_id"), table_name="triage_event")
    op.drop_column("triage_event", "batch_id")
    op.drop_index(op.f("ix_listing_group_key_override"), table_name="listing")
    op.drop_column("listing", "group_key_override_reason")
    op.drop_column("listing", "group_key_override")
