"""Individual and bulk triage routes."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from ..auth import secret_matches
from ..db import session_scope
from ..insights import for_listing as insights_for_listing
from ..market import for_listing as market_for_listing
from ..models import Listing, Triage, TriageEvent, utcnow
from ..querying import _unseen
from .auth_routes import HOME_PATH
from .common import ensure_auth, require_csrf, settings_of, templates
from .queries import Filters, card_payload, sources_count
from .state import (
    BULK_ACTIONS,
    BULK_DECISIONS,
    BULK_TOO_MANY,
    DECISIONS,
    INVALID_DECISION,
    LISTING_NOT_FOUND,
    MAX_BULK,
    bulk_statement,
    bulk_token,
    safe_next,
    with_params,
)

router = APIRouter()


@router.post(
    "/triagem/{listing_id}",
    response_class=HTMLResponse,
    responses={400: {"description": "decisão inválida"}, 404: {"description": LISTING_NOT_FOUND}},
)
def triage(
    listing_id: int,
    request: Request,
    decision: str = Form(...),
    mode: str = Form("novos"),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Record a decision for one listing."""
    ensure_auth(request)
    target = safe_next(next_url)

    if decision not in DECISIONS:
        if target:
            return RedirectResponse(with_params(target, flash="error", card=listing_id), 303)
        raise HTTPException(status_code=400, detail=INVALID_DECISION)

    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            if target:
                return RedirectResponse(with_params(target, flash="error", card=listing_id), 303)
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)

        row = session.get(Triage, listing_id)
        if row is None:
            row = Triage(listing_id=listing_id)
            session.add(row)

        if decision == "seen":
            row.seen = True
        else:
            row.seen = True
            row.interested = decision
        row.classified_at = utcnow()
        row.updated_at = utcnow()
        session.add(TriageEvent(listing_id=listing_id, decision=decision))
        session.flush()
        interested = row.interested

    labels = {"yes": "Interessa", "no": "Não", "maybe": "Talvez", "seen": "Visto"}

    if target:
        # Plain form post: the browser navigates, so the server owns the whole flow.
        return RedirectResponse(
            with_params(target, flash=decision, decided=listing_id), 303
        )

    return templates.TemplateResponse(
        request,
        "partials/after_triage.html",
        {"listing_id": listing_id, "label": labels[decision], "mode": mode, "interested": interested},
    )


def _decision_stack(session, listing_id: int) -> list:
    history = session.scalars(
        select(TriageEvent)
        .where(
            TriageEvent.listing_id == listing_id,
            TriageEvent.decision.in_(DECISIONS | {"undo", "bulk_undo"}),
        )
        .order_by(TriageEvent.created_at, TriageEvent.id)
    )
    stack = []
    for event in history:
        if event.decision in DECISIONS:
            choice = event.decision if event.decision != "seen" else (stack[-1][0] if stack else None)
            stack.append((choice, event.created_at))
        elif stack:
            stack.pop()
    if stack:
        stack.pop()
    return stack


@router.post(
    "/triagem/{listing_id}/undo",
    response_class=HTMLResponse,
    responses={404: {"description": LISTING_NOT_FOUND}},
)
def undo(
    listing_id: int,
    request: Request,
    mode: str = Form("novos"),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Restore one listing to its state before its latest outstanding decision."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)

        stack = _decision_stack(session, listing_id)
        session.add(TriageEvent(listing_id=listing_id, decision="undo"))

        row = session.get(Triage, listing_id)
        if row is not None:
            row.seen = bool(stack)
            row.interested, row.classified_at = stack[-1] if stack else (None, None)
            row.updated_at = utcnow()

        card = card_payload(
            listing,
            row,
            sources_count(session, listing),
            insight=insights_for_listing(session, listing, settings),
            median=market_for_listing(session, listing, settings),
        )

    target = safe_next(next_url)
    if target:
        # Plain form post (deck banner): go back to the deck after undoing.
        return RedirectResponse(target, 303)

    return templates.TemplateResponse(
        request,
        "partials/undo.html",
        {"card": card, "mode": mode, "listing_id": listing_id, "interested": card["interested"]},
    )


# --------------------------------------------------------------------------- bulk triage




@router.post(
    "/triagem/lote/preview",
    response_class=HTMLResponse,
    responses={400: {"description": INVALID_DECISION}},
)
def bulk_preview(
    request: Request,
    q: str = Form(""),
    decision: str = Form(...),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Show how many unseen listings the bulk decision would touch."""
    ensure_auth(request)
    if decision not in BULK_DECISIONS:
        raise HTTPException(status_code=400, detail=INVALID_DECISION)
    settings = settings_of(request)
    filters = Filters.from_query_string(q)
    with session_scope(settings) as session:
        listings = list(session.scalars(bulk_statement(filters).limit(MAX_BULK + 1)))
    count = len(listings)
    too_many = count > MAX_BULK
    return templates.TemplateResponse(
        request,
        "bulk_confirm.html",
        {
            "request": request,
            "count": count,
            "decision": decision,
            "decision_label": BULK_ACTIONS[decision],
            "q": q,
            "next_url": safe_next(next_url) or HOME_PATH,
            "filters": filters,
            "too_many": too_many,
            "limit": MAX_BULK,
            "token": bulk_token(listings),
            "error": BULK_TOO_MANY.format(limit=MAX_BULK) if too_many else None,
        },
    )


def _bulk_confirm(
    request: Request,
    listings: list[Listing],
    confirm: dict,
    *,
    error: str,
    status_code: int,
) -> Response:
    return templates.TemplateResponse(
        request,
        "bulk_confirm.html",
        {
            "request": request,
            "count": len(listings),
            **confirm,
            "too_many": len(listings) > MAX_BULK,
            "limit": MAX_BULK,
            "token": bulk_token(listings),
            "error": error,
        },
        status_code=status_code,
    )


def _apply_bulk(session, listings: list[Listing], decision: str, now, batch_id: str) -> int:
    ids = [listing.id for listing in listings]
    # Lock parents too: an unseen listing may not have a Triage row yet.
    session.execute(select(Listing.id).where(Listing.id.in_(ids)).order_by(Listing.id).with_for_update()).all()
    existing = {
        row.listing_id: row
        for row in session.scalars(
            select(Triage).where(Triage.listing_id.in_(ids)).order_by(Triage.listing_id)
            .with_for_update().execution_options(populate_existing=True)
        )
    }
    unseen = set(session.scalars(
        select(Listing.id).outerjoin(Triage, Triage.listing_id == Listing.id)
        .where(Listing.id.in_(ids), _unseen())
    ))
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


@router.post(
    "/triagem/lote/aplicar",
    responses={400: {"description": INVALID_DECISION}},
)
# pylint: disable=too-many-branches
def bulk_apply(
    request: Request,
    q: str = Form(""),
    token: str = Form(""),
    decision: str = Form(...),
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Apply one decision to every unseen listing matching the filters."""
    ensure_auth(request)
    if decision not in BULK_DECISIONS:
        raise HTTPException(status_code=400, detail=INVALID_DECISION)
    settings = settings_of(request)
    filters = Filters.from_query_string(q)
    now = utcnow()
    batch_id = uuid4().hex
    confirm = {
        "decision": decision,
        "decision_label": BULK_ACTIONS[decision],
        "q": q,
        "next_url": safe_next(next_url) or HOME_PATH,
        "filters": filters,
    }
    with session_scope(settings) as session:
        listings = list(session.scalars(bulk_statement(filters).limit(MAX_BULK + 1)))
        if len(listings) > MAX_BULK:
            return _bulk_confirm(
                request,
                listings,
                confirm,
                error=BULK_TOO_MANY.format(limit=MAX_BULK),
                status_code=400,
            )
        if not secret_matches(token, bulk_token(listings)):
            return _bulk_confirm(
                request,
                listings,
                confirm,
                error="A lista mudou desde a prévia. Confirme novamente.",
                status_code=409,
            )
        applied = _apply_bulk(session, listings, decision, now, batch_id)
    target = safe_next(next_url) or HOME_PATH
    return RedirectResponse(
        with_params(target, bulk=decision, count=applied, batch=batch_id), 303
    )


@router.post("/triagem/lote/desfazer/{batch_id}")
def bulk_undo(
    batch_id: str,
    request: Request,
    next_url: str = Form("", alias="next"),
    _csrf: None = Depends(require_csrf),
) -> Response:
    """Undo a bulk decision only where no later classification event exists."""
    ensure_auth(request)
    settings = settings_of(request)
    reverted = 0
    with session_scope(settings) as session:
        events = list(
            session.scalars(
                select(TriageEvent)
                .where(TriageEvent.batch_id == batch_id, TriageEvent.decision.in_(BULK_DECISIONS))
                .order_by(TriageEvent.id)
            )
        )
        for event in events:
            row = session.get(Triage, event.listing_id, with_for_update=True)
            latest = session.scalar(
                select(TriageEvent)
                .where(
                    TriageEvent.listing_id == event.listing_id,
                    TriageEvent.decision.in_(DECISIONS | {"undo", "bulk_undo"}),
                )
                .order_by(TriageEvent.created_at.desc(), TriageEvent.id.desc())
                .limit(1)
            )
            if latest is None or latest.id != event.id:
                continue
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
    target = safe_next(next_url) or HOME_PATH
    return RedirectResponse(with_params(target, bulk_undo=reverted), 303)
