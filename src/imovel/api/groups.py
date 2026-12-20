"""Manual dedupe corrections API: split or merge listings."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..db import session_scope
from ..models import Listing
from .common import ensure_auth, require_csrf, settings_of

router = APIRouter()
LISTING_NOT_FOUND = "imóvel não encontrado"


class MergeBody(BaseModel):
    """Target listing for a group merge."""

    target_id: int = 0


@router.post("/listings/{listing_id}/split", responses={404: {"description": LISTING_NOT_FOUND}})
def split_listing(listing_id: int, request: Request) -> dict:
    """Give one listing its own manual group key."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        listing.group_key_override = f"manual:{uuid4().hex}"
        listing.group_key_override_reason = "separado manualmente"
    return {"ok": True}


@router.post("/listings/{listing_id}/merge", responses={404: {"description": LISTING_NOT_FOUND}})
def merge_listing(listing_id: int, request: Request, body: MergeBody) -> dict:
    """Put two listings in the same manual group."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        target = session.get(Listing, body.target_id)
        if listing is None or target is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        key = target.group_key_override or target.group_key or f"manual:{target.id}"
        listing.group_key_override = key
        target.group_key_override = key
        listing.group_key_override_reason = f"mesclado com {target.id}"
        target.group_key_override_reason = f"mesclado com {listing.id}"
    return {"ok": True}


@router.post("/listings/{listing_id}/group/reset", responses={404: {"description": LISTING_NOT_FOUND}})
def reset_group(listing_id: int, request: Request) -> dict:
    """Drop the manual correction and go back to the heuristic group key."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        listing.group_key_override = None
        listing.group_key_override_reason = None
    return {"ok": True}
