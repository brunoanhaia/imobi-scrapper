"""Individual triage, undo, notes and bulk actions API."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from ..auth import secret_matches
from ..db import session_scope
from ..insights import for_listing as insights_for_listing
from ..market import for_listing as market_for_listing
from ..models import Listing, Triage, TriageEvent, utcnow
from ..querying import Filters, _unseen
from ..triage_history import replay_stack
from ..web.common import RESTORED_DATABASE
from ..web.queries import card_payload, sources_count
from ..web.state import (
    BULK_ACTIONS,
    BULK_DECISIONS,
    BULK_TOO_MANY,
    DECISIONS,
    INVALID_DECISION,
    LISTING_NOT_FOUND,
    MAX_BULK,
    bulk_statement,
    bulk_token,
)
from .common import ensure_auth, require_csrf, settings_of, triage_payload
from .listings import _filters_payload

router = APIRouter()

MAX_NOTES = 2000
DECISION_LABELS = {"yes": "Interessa", "no": "Não", "maybe": "Talvez", "seen": "Visto"}


class DecisionBody(BaseModel):
    """Decision for a single listing."""

    decision: str = ""
    database_epoch: str = ""


class NotesBody(BaseModel):
    """Replacement notes for a listing."""

    notes: str = ""


class BulkPreviewBody(BaseModel):
    """Filters and decision for a bulk preview."""

    q: str = ""
    decision: str = ""


class BulkApplyBody(BaseModel):
    """Confirmed bulk decision and preview parameters."""

    q: str = ""
    token: str = ""
    decision: str = ""


def _card_for(session, listing: Listing, settings) -> dict:
    return card_payload(
        listing,
        session.get(Triage, listing.id),
        sources_count(session, listing),
        insight=insights_for_listing(session, listing, settings),
        median=market_for_listing(session, listing, settings),
    )


@router.post(
    "/listings/{listing_id}/triage",
    responses={
        400: {"description": INVALID_DECISION},
        404: {"description": LISTING_NOT_FOUND},
        409: {"description": RESTORED_DATABASE},
    },
)
def triage(listing_id: int, request: Request, body: DecisionBody) -> dict:
    """Record a decision for one listing."""
    ensure_auth(request)
    require_csrf(request)
    if body.decision not in DECISIONS:
        raise HTTPException(status_code=400, detail=INVALID_DECISION)
    if (
        body.database_epoch
        and body.database_epoch != request.app.state.database_epoch.current()
    ):
        raise HTTPException(status_code=409, detail=RESTORED_DATABASE)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        row = session.get(Triage, listing_id)
        if row is None:
            row = Triage(listing_id=listing_id)
            session.add(row)
        if body.decision == "seen":
            row.seen = True
        else:
            row.seen = True
            row.interested = body.decision
        row.classified_at = utcnow()
        row.updated_at = utcnow()
        session.add(TriageEvent(listing_id=listing_id, decision=body.decision))
        session.flush()
        updated = triage_payload(row)
        interested = row.interested
        card = _card_for(session, listing, settings)
    return {
        "ok": True,
        "listing_id": listing_id,
        "decision": body.decision,
        "label": DECISION_LABELS[body.decision],
        "interested": interested,
        "triage": updated,
        "card": card,
    }


def _decision_stack(session, listing_id: int) -> list:
    history = session.scalars(
        select(TriageEvent)
        .where(
            TriageEvent.listing_id == listing_id,
            TriageEvent.decision.in_(DECISIONS | {"undo", "bulk_undo", "undo_stack"}),
        )
        .order_by(TriageEvent.created_at, TriageEvent.id)
    )
    stack = replay_stack(history)
    if stack:
        stack.pop()
    return stack


@router.post("/listings/{listing_id}/undo", responses={404: {"description": LISTING_NOT_FOUND}})
def undo(listing_id: int, request: Request) -> dict:
    """Restore one listing to its state before its latest outstanding decision."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        stack = _decision_stack(session, listing_id)
        session.add(TriageEvent(listing_id=listing_id, decision="undo_stack"))
        row = session.get(Triage, listing_id)
        if row is not None:
            row.seen = bool(stack)
            row.interested, row.classified_at = stack[-1] if stack else (None, None)
            row.updated_at = utcnow()
        card = _card_for(session, listing, settings)
    return {"ok": True, "listing_id": listing_id, "card": card, "interested": card["interested"]}


@router.put(
    "/listings/{listing_id}/notes", responses={404: {"description": LISTING_NOT_FOUND}}
)
def save_note(listing_id: int, request: Request, body: NotesBody) -> dict:
    """Persist the user's note for one listing without touching scraper fields."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    clean = body.notes.strip()[:MAX_NOTES]
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        row = session.get(Triage, listing_id)
        if row is None:
            row = Triage(listing_id=listing_id)
            session.add(row)
        row.notes = clean or None
        row.updated_at = utcnow()
        session.add(TriageEvent(listing_id=listing_id, decision="nota"))
    return {"ok": True, "notes": clean or None}


@router.post("/bulk/preview", responses={400: {"description": INVALID_DECISION}})
def bulk_preview(request: Request, body: BulkPreviewBody) -> dict:
    """Show how many unseen listings a bulk decision would touch."""
    ensure_auth(request)
    require_csrf(request)
    if body.decision not in BULK_DECISIONS:
        raise HTTPException(status_code=400, detail=INVALID_DECISION)
    settings = settings_of(request)
    filters = Filters.from_query_string(body.q)
    with session_scope(settings) as session:
        listings = list(session.scalars(bulk_statement(filters).limit(MAX_BULK + 1)))
    count = len(listings)
    too_many = count > MAX_BULK
    return {
        "count": count,
        "decision": body.decision,
        "decision_label": BULK_ACTIONS[body.decision],
        "q": body.q,
        "filters": _filters_payload(filters),
        "too_many": too_many,
        "limit": MAX_BULK,
        "token": bulk_token(listings),
        "error": BULK_TOO_MANY.format(limit=MAX_BULK) if too_many else None,
    }


def _apply_bulk(session, listings: list[Listing], decision: str, now, batch_id: str) -> int:
    ids = [listing.id for listing in listings]
    session.execute(
        select(Listing.id).where(Listing.id.in_(ids)).order_by(Listing.id).with_for_update()
    ).all()
    existing = {
        row.listing_id: row
        for row in session.scalars(
            select(Triage)
            .where(Triage.listing_id.in_(ids))
            .order_by(Triage.listing_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    unseen = set(
        session.scalars(
            select(Listing.id)
            .outerjoin(Triage, Triage.listing_id == Listing.id)
            .where(Listing.id.in_(ids), _unseen())
        )
    )
    for listing in listings:
        if listing.id not in unseen:
            continue
        row = existing.get(listing.id)
        if row is None:
            row = Triage(listing_id=listing.id)
            session.add(row)
        row.seen = True
        row.interested = decision
        row.classified_at = now
        row.updated_at = now
        session.add(TriageEvent(listing_id=listing.id, decision=decision, batch_id=batch_id))
    return len(unseen)


def _bulk_conflict(body: BulkApplyBody, listings: list[Listing], error: str, status: int):
    return JSONResponse(
        {
            "detail": error,
            "error": error,
            "count": len(listings),
            "decision": body.decision,
            "decision_label": BULK_ACTIONS[body.decision],
            "q": body.q,
            "filters": _filters_payload(Filters.from_query_string(body.q)),
            "too_many": len(listings) > MAX_BULK,
            "limit": MAX_BULK,
            "token": bulk_token(listings),
        },
        status_code=status,
    )


@router.post("/bulk/apply", responses={400: {"description": INVALID_DECISION}})
def bulk_apply(request: Request, body: BulkApplyBody):
    """Apply one decision to every unseen listing matching the filters."""
    ensure_auth(request)
    require_csrf(request)
    if body.decision not in BULK_DECISIONS:
        raise HTTPException(status_code=400, detail=INVALID_DECISION)
    settings = settings_of(request)
    filters = Filters.from_query_string(body.q)
    now = utcnow()
    batch_id = uuid4().hex
    with session_scope(settings) as session:
        listings = list(session.scalars(bulk_statement(filters).limit(MAX_BULK + 1)))
        if len(listings) > MAX_BULK:
            return _bulk_conflict(body, listings, BULK_TOO_MANY.format(limit=MAX_BULK), status=400)
        if not secret_matches(body.token, bulk_token(listings)):
            return _bulk_conflict(
                body,
                listings,
                "A lista mudou desde a prévia. Confirme novamente.",
                status=409,
            )
        applied = _apply_bulk(session, listings, body.decision, now, batch_id)
    return {
        "ok": True,
        "applied": applied,
        "batch_id": batch_id,
        "decision": body.decision,
        "decision_label": BULK_ACTIONS[body.decision],
        "q": body.q,
    }


@router.post("/bulk/{batch_id}/undo")
def bulk_undo(batch_id: str, request: Request) -> dict:
    """Undo a bulk decision only where no later classification event exists."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    reverted = 0
    with session_scope(settings) as session:
        events = list(
            session.scalars(
                select(TriageEvent)
                .where(
                    TriageEvent.batch_id == batch_id,
                    TriageEvent.decision.in_(BULK_DECISIONS),
                )
                .order_by(TriageEvent.id)
            )
        )
        if not events:
            return {"ok": True, "reverted": 0}
        listing_ids = {event.listing_id for event in events}
        rows = {
            row.listing_id: row
            for row in session.scalars(
                select(Triage)
                .where(Triage.listing_id.in_(listing_ids))
                .order_by(Triage.listing_id)
                .with_for_update()
            )
        }
        latest_query = (
            select(
                TriageEvent.id.label("event_id"),
                TriageEvent.listing_id.label("listing_id"),
                func.row_number()
                .over(
                    partition_by=TriageEvent.listing_id,
                    order_by=(TriageEvent.created_at.desc(), TriageEvent.id.desc()),
                )
                .label("position"),
            )
            .where(
                TriageEvent.listing_id.in_(listing_ids),
                TriageEvent.decision.in_(DECISIONS | {"undo", "bulk_undo", "undo_stack"}),
            )
            .subquery()
        )
        latest_by_listing = dict(
            session.execute(
                select(latest_query.c.listing_id, latest_query.c.event_id).where(
                    latest_query.c.position == 1
                )
            ).all()
        )
        for event in events:
            if latest_by_listing.get(event.listing_id) != event.id:
                continue
            row = rows.get(event.listing_id)
            if row is not None:
                row.seen = False
                row.interested = None
                row.classified_at = None
                row.updated_at = utcnow()
            session.add(
                TriageEvent(
                    listing_id=event.listing_id,
                    decision="bulk_undo",
                    batch_id=batch_id,
                )
            )
            reverted += 1
    return {"ok": True, "reverted": reverted}
