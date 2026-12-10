"""Retention of run rows, price history and triage events."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from imovel.config import Settings
from imovel.db import create_all, session_scope
from imovel.maintenance import prune
from imovel.models import Listing, PriceHistory, Run, Source, TriageEvent


def test_prune_keeps_the_newest_rows(tmp_path):
    """Only rows beyond the configured limits are deleted."""
    settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'm.db'}")
    create_all(settings)
    now = datetime.now(UTC)

    with session_scope(settings) as session:
        session.add(Source(id="s", name="S", type="json_ld", config={}, enabled=True))
        listing = Listing(source_id="s", external_id="1", url="https://x/1", is_active=True)
        session.add(listing)
        session.flush()
        for days in range(5):
            session.add(Run(source_id="s", started_at=now - timedelta(days=days)))
        for days in (0, 40, 80):
            session.add(
                PriceHistory(
                    listing_id=listing.id,
                    price=Decimal("100"),
                    seen_at=now - timedelta(days=days),
                )
            )
        for days in range(5):
            session.add(
                TriageEvent(
                    listing_id=listing.id,
                    decision="yes",
                    created_at=now - timedelta(days=days),
                )
            )

    stats = prune(settings, keep_runs=2, history_days=30, keep_events=3)

    assert stats == {"runs": 3, "price_history": 2, "triage_events": 2}
