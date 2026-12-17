"""Operational status API: source health, image proxy and latest digest."""

from __future__ import annotations

from fastapi import APIRouter, Request
from sqlalchemy import select

from ..db import session_scope
from ..health import banner_message, source_health
from ..models import DigestRun
from .common import ensure_auth, require_csrf, settings_of

router = APIRouter()


def _digest_payload(row: DigestRun | None) -> dict | None:
    if row is None:
        return None
    return {
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "channel": row.channel,
        "status": row.status,
        "error": row.error,
    }


@router.get("/status")
def status(request: Request) -> dict:
    """Show source runs, image cache and digest state for the operator."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        sources = source_health(session, settings)
        digest = session.scalar(select(DigestRun).order_by(DigestRun.id.desc()).limit(1))
        digest_data = _digest_payload(digest)
    proxy = getattr(request.app.state, "image_proxy", None)
    image_stats = proxy.stats() if proxy is not None and hasattr(proxy, "stats") else {}
    public_sources = [
        {
            **row,
            "last_run_at": row["last_run_at"].isoformat() if row["last_run_at"] else None,
        }
        for row in sources
    ]
    return {
        "sources": public_sources,
        "degraded": [row for row in public_sources if row["verdict"] != "ok"],
        "banner": banner_message(sources),
        "image_stats": image_stats,
        "digest": digest_data,
        "tz": settings.tz,
    }


@router.post("/images/clear-misses")
def clear_image_misses(request: Request) -> dict:
    """Drop negative-cache markers so failed images are retried."""
    ensure_auth(request)
    require_csrf(request)
    proxy = getattr(request.app.state, "image_proxy", None)
    if proxy is not None and hasattr(proxy, "clear_misses"):
        removed = proxy.clear_misses()
        return {"ok": proxy.stats()["misses"] == 0, "removed": removed}
    return {"ok": False, "removed": 0}
