"""Operational health summaries for the status page and the triage banner."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import Settings
from .models import Run, RunStatus, Source, utcnow


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def source_health(session: Session, settings: Settings) -> list[dict[str, Any]]:
    """Return the latest run for every source plus a coarse health verdict."""
    stale_hours = int(getattr(settings, "source_stale_hours", 24))
    now = utcnow()
    latest_ids = select(func.max(Run.id)).group_by(Run.source_id)
    runs = {
        run.source_id: run
        for run in session.scalars(select(Run).where(Run.id.in_(latest_ids)))
    }
    result: list[dict[str, Any]] = []
    for source in session.scalars(select(Source).order_by(Source.id)):
        run = runs.get(source.id)
        finished = _aware(run.finished_at or run.started_at) if run else None
        age_hours = ((now - finished).total_seconds() / 3600) if finished else None
        if not source.enabled:
            verdict = "off"
        elif run is None:
            verdict = "missing"
        elif run.status in {RunStatus.failed.value, RunStatus.suspect.value}:
            verdict = "degraded"
        elif age_hours is not None and age_hours > stale_hours:
            verdict = "stale"
        else:
            verdict = "ok"
        result.append(
            {
                "id": source.id,
                "name": source.name,
                "enabled": source.enabled,
                "status": run.status if run else None,
                "last_run_at": finished,
                "age_hours": round(age_hours, 1) if age_hours is not None else None,
                "kept": run.kept if run else 0,
                "failed_requests": run.failed_requests if run else 0,
                "error": (run.error or "")[:200] if run else "",
                "verdict": verdict,
            }
        )
    return result


def degraded_sources(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only the sources that deserve a warning banner."""
    return [row for row in rows if row["verdict"] in {"missing", "degraded", "stale"}]


def banner_message(rows: list[dict[str, Any]]) -> str:
    """Short, non-technical banner text for the triage pages."""
    bad = degraded_sources(rows)
    if not bad:
        return ""
    names = ", ".join(row["name"] for row in bad[:3])
    suffix = "" if len(bad) <= 3 else f" e mais {len(bad) - 3}"
    return f"Atenção: coleta com problema em {names}{suffix}. Veja /status."
