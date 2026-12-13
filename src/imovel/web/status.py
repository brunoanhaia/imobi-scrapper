"""Operational status page: source health, image proxy and latest digest."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from ..db import session_scope
from ..health import banner_message, source_health
from ..models import DigestRun
from .common import ensure_auth, require_csrf, settings_of, templates

router = APIRouter()


@router.get("/status", response_class=HTMLResponse)
def status_page(request: Request) -> HTMLResponse:
    """Show source runs, image cache and digest state for the operator."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        sources = source_health(session, settings)
        digest = session.scalar(select(DigestRun).order_by(DigestRun.id.desc()).limit(1))
    proxy = getattr(request.app.state, "image_proxy", None)
    image_stats = proxy.stats() if proxy is not None and hasattr(proxy, "stats") else {}
    return templates.TemplateResponse(
        request,
        "status.html",
        {
            "request": request,
            "sources": sources,
            "degraded": [row for row in sources if row["verdict"] != "ok"],
            "banner": banner_message(sources),
            "image_stats": image_stats,
            "digest": digest,
            "title": "Status",
        },
    )


@router.post("/status/imagens/limpar")
def clear_image_misses(
    request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> RedirectResponse:
    """Drop negative-cache markers so failed images are retried."""
    ensure_auth(request)
    proxy = getattr(request.app.state, "image_proxy", None)
    if proxy is not None and hasattr(proxy, "clear_misses"):
        proxy.clear_misses()
    return RedirectResponse("/status", status_code=303)
