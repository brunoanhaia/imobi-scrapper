"""Manual dedupe corrections: split one listing or merge it into another group."""

from __future__ import annotations

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import or_, select

from ..db import session_scope
from ..models import Listing
from ..querying import effective_group_key
from .common import ensure_auth, require_csrf, settings_of

router = APIRouter()
LISTING_NOT_FOUND = "imóvel não encontrado"
NOT_FOUND = {404: {"description": LISTING_NOT_FOUND}}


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


def merge_targets(session, listing_id: int, search: str) -> list[Listing]:
    """Find active listings by title or address, including listings in other groups."""
    if not search:
        return []
    return list(
        session.scalars(
            select(Listing)
            .where(
                Listing.id != listing_id,
                Listing.is_active.is_(True),
                or_(
                    Listing.title.icontains(search, autoescape=True),
                    Listing.address.icontains(search, autoescape=True),
                ),
            )
            .order_by(Listing.id.desc())
            .limit(20)
        )
    )


@router.post("/grupo/{listing_id}/separar", responses=NOT_FOUND)
def split_listing(
    listing_id: int, request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> RedirectResponse:
    """Give one listing its own manual group key."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        listing.group_key_override = f"manual:{uuid4().hex}"
        listing.group_key_override_reason = "separado manualmente"
    return RedirectResponse(f"/imovel/{listing_id}", status_code=303)


@router.post("/grupo/{listing_id}/mesclar", responses=NOT_FOUND)
def merge_listing(
    listing_id: int,
    request: Request,
    target_id: int = Form(...),
    _csrf: Annotated[None, Depends(require_csrf)] = None,
) -> RedirectResponse:
    """Put two listings in the same manual group."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        target = session.get(Listing, target_id)
        if listing is None or target is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        key = target.group_key_override or target.group_key or f"manual:{target.id}"
        listing.group_key_override = key
        target.group_key_override = key
        listing.group_key_override_reason = f"mesclado com {target.id}"
        target.group_key_override_reason = f"mesclado com {listing.id}"
    return RedirectResponse(f"/imovel/{listing_id}", status_code=303)


@router.post("/grupo/{listing_id}/redefinir", responses=NOT_FOUND)
def reset_group(
    listing_id: int, request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> RedirectResponse:
    """Drop the manual correction and go back to the heuristic group key."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        listing.group_key_override = None
        listing.group_key_override_reason = None
    return RedirectResponse(f"/imovel/{listing_id}", status_code=303)
