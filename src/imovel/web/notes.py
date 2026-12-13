"""Triage notes: a small authenticated endpoint used by the detail page."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from ..db import session_scope
from ..models import Triage, TriageEvent, utcnow
from .common import ensure_auth, require_csrf, settings_of

router = APIRouter()
MAX_NOTES = 2000


@router.post("/triagem/{listing_id}/nota")
def save_note(
    listing_id: int,
    request: Request,
    notes: str = Form(""),
    next_url: str = Form("", alias="next"),
    _csrf: Annotated[None, Depends(require_csrf)] = None,
) -> RedirectResponse:
    """Persist the user's note for one listing without touching the scraper fields."""
    ensure_auth(request)
    settings = settings_of(request)
    clean = notes.strip()[:MAX_NOTES]
    with session_scope(settings) as session:
        row = session.get(Triage, listing_id)
        if row is None:
            row = Triage(listing_id=listing_id)
            session.add(row)
        row.notes = clean or None
        row.updated_at = utcnow()
        session.add(TriageEvent(listing_id=listing_id, decision="nota"))
    target = (
        next_url
        if next_url.startswith("/") and not next_url.startswith("//")
        else f"/imovel/{listing_id}"
    )
    return RedirectResponse(target, status_code=303)
