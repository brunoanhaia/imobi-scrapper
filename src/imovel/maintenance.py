"""Retention for the append-only audit and history tables."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import Settings
from .db import session_scope
from .models import Listing, PriceHistory, Run, TriageEvent, utcnow


def prune(
    settings: Settings,
    keep_runs: int = 500,
    history_days: int = 730,
    keep_events: int = 5000,
) -> dict[str, int]:
    """Delete old ``run`` rows, price history and triage events; return the counts."""
    stats: dict[str, int] = {}
    with session_scope(settings) as session:
        stats["runs"] = _prune_runs(session, keep_runs)
        stats["price_history"] = _prune_history(session, history_days)
        stats["triage_events"] = _prune_events(session, keep_events)
    return stats


def _prune_runs(session: Session, keep: int) -> int:
    if keep < 0:
        return 0
    keep_ids = select(Run.id).order_by(Run.started_at.desc(), Run.id.desc()).limit(keep)
    return session.execute(delete(Run).where(Run.id.notin_(keep_ids))).rowcount or 0


def _prune_history(session: Session, days: int) -> int:
    if days < 0:
        return 0
    cutoff = utcnow() - timedelta(days=days)
    # Keep the newest point for every active listing: it is the current price shown in the UI.
    ranked = (
        select(
            PriceHistory.id,
            func.row_number()
            .over(
                partition_by=PriceHistory.listing_id,
                order_by=(PriceHistory.seen_at.desc(), PriceHistory.id.desc()),
            )
            .label("rank"),
        )
        .join(Listing, Listing.id == PriceHistory.listing_id)
        .where(Listing.is_active.is_(True))
        .subquery()
    )
    keep_ids = list(session.scalars(select(ranked.c.id).where(ranked.c.rank == 1)))
    statement = delete(PriceHistory).where(PriceHistory.seen_at < cutoff)
    if keep_ids:
        statement = statement.where(PriceHistory.id.notin_(keep_ids))
    return session.execute(statement).rowcount or 0


def _prune_events(session: Session, keep: int) -> int:
    if keep < 0:
        return 0
    keep_ids = (
        select(TriageEvent.id)
        .order_by(TriageEvent.created_at.desc(), TriageEvent.id.desc())
        .limit(keep)
    )
    return session.execute(delete(TriageEvent).where(TriageEvent.id.notin_(keep_ids))).rowcount or 0
