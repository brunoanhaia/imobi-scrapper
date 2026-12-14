"""Retention for the append-only audit and history tables."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import Settings
from .db import session_scope
from .models import Listing, PriceHistory, Run, TriageEvent, utcnow
from .triage_history import baseline_decision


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
    # Keep both observations needed for price-drop badges and filters on active listings.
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
    keep_ids = select(ranked.c.id).where(ranked.c.rank <= 2)
    statement = delete(PriceHistory).where(PriceHistory.seen_at < cutoff)
    statement = statement.where(PriceHistory.id.notin_(keep_ids))
    return session.execute(statement).rowcount or 0


def _prune_events(session: Session, keep: int) -> int:
    if keep < 0:
        return 0
    if keep == 0:
        return session.execute(delete(TriageEvent)).rowcount or 0
    keep_ids = list(
        session.scalars(
            select(TriageEvent.id)
            .order_by(TriageEvent.created_at.desc(), TriageEvent.id.desc())
            .limit(keep)
        )
    )
    keep_set = set(keep_ids)
    affected = list(
        session.scalars(
            select(TriageEvent.listing_id)
            .where(TriageEvent.id.notin_(keep_set))
            .distinct()
        )
    )
    baselines: list[tuple[int, str, object]] = []
    for listing_id in affected:
        events = list(
            session.scalars(
                select(TriageEvent)
                .where(TriageEvent.listing_id == listing_id)
                .order_by(TriageEvent.created_at, TriageEvent.id)
            )
        )
        deleted = [event for event in events if event.id not in keep_set]
        decision = baseline_decision(deleted)
        if decision is None:
            continue
        retained = [event for event in events if event.id in keep_set]
        when = (
            retained[0].created_at - timedelta(microseconds=1)
            if retained
            else deleted[-1].created_at + timedelta(microseconds=1)
        )
        baselines.append((listing_id, decision, when))
    removed = session.execute(delete(TriageEvent).where(TriageEvent.id.notin_(keep_set))).rowcount or 0
    for listing_id, decision, when in baselines:
        session.add(TriageEvent(listing_id=listing_id, decision=decision, created_at=when))
    return removed
