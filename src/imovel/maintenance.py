"""Retention for the append-only audit and history tables."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import Settings
from .db import session_scope
from .models import PriceHistory, Run, TriageEvent, utcnow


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
    return (
        session.execute(delete(PriceHistory).where(PriceHistory.seen_at < cutoff)).rowcount
        or 0
    )


def _prune_events(session: Session, keep: int) -> int:
    if keep < 0:
        return 0
    keep_ids = (
        select(TriageEvent.id)
        .order_by(TriageEvent.created_at.desc(), TriageEvent.id.desc())
        .limit(keep)
    )
    return session.execute(delete(TriageEvent).where(TriageEvent.id.notin_(keep_ids))).rowcount or 0
