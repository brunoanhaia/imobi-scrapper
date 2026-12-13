"""Manual dedupe corrections: split one listing or merge it into another group."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from ..db import session_scope
from ..models import Listing
from ..querying import effective_group_key
from .common import ensure_auth, require_csrf, settings_of

router = APIRouter()


def group_members(session, listing: Listing) -> list[Listing]:
    key = listing.group_key_override or listing.group_key
    if not key:
        return []
    return list(
        session.scalars(
            select(Listing)
            .where(
                effective_group_key() == key,
                Listing.is_active.is_(True),
            )
            .order_by(Listing.price.asc().nulls_last())
        )
    )


@router.post("/grupo/{listing_id}/separar")
def split_listing(
    listing_id: int, request: Request, _csrf: None = Depends(require_csrf)
) -> RedirectResponse:
    """Give one listing its own manual group key."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail="imóvel não encontrado")
        listing.group_key_override = f"manual:{listing.id}"
        listing.group_key_override_reason = "separado manualmente"
    return RedirectResponse(f"/imovel/{listing_id}", status_code=303)


@router.post("/grupo/{listing_id}/mesclar")
def merge_listing(
    listing_id: int,
    request: Request,
    target_id: int = Form(...),
    _csrf: None = Depends(require_csrf),
) -> RedirectResponse:
    """Put two listings in the same manual group."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        target = session.get(Listing, target_id)
        if listing is None or target is None:
            raise HTTPException(status_code=404, detail="imóvel não encontrado")
        key = target.group_key_override or target.group_key or f"manual:{target.id}"
        listing.group_key_override = key
        target.group_key_override = key
        listing.group_key_override_reason = f"mesclado com {target.id}"
        target.group_key_override_reason = f"mesclado com {listing.id}"
    return RedirectResponse(f"/imovel/{listing_id}", status_code=303)


@router.post("/grupo/{listing_id}/redefinir")
def reset_group(
    listing_id: int, request: Request, _csrf: None = Depends(require_csrf)
) -> RedirectResponse:
    """Drop the manual correction and go back to the heuristic group key."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail="imóvel não encontrado")
        listing.group_key_override = None
        listing.group_key_override_reason = None
    return RedirectResponse(f"/imovel/{listing_id}", status_code=303)
