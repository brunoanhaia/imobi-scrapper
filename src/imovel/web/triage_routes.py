"""Individual and bulk triage routes."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from ..db import session_scope
from ..insights import for_listing as insights_for_listing
from ..market import for_listing as market_for_listing
from ..models import Listing, Triage, TriageEvent, utcnow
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

    labels = {"yes": "Interessa", "no": "Não", "maybe": "Talvez", "seen": "Visto"}

    if target:
        # Plain form post: the browser navigates, so the server owns the whole flow.
        return RedirectResponse(
            with_params(target, flash=decision, decided=listing_id), 303
        )

    return templates.TemplateResponse(
        request,
        "partials/after_triage.html",
        {"listing_id": listing_id, "label": labels[decision], "mode": mode},
    )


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
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)

        history = list(
            session.scalars(
                select(TriageEvent)
                .where(
                    TriageEvent.listing_id == listing_id,
                    TriageEvent.decision.in_(DECISIONS),
                )
                .order_by(TriageEvent.created_at.desc(), TriageEvent.id.desc())
                .limit(2)
            )
        )
        previous = history[1] if len(history) > 1 else None
        session.add(TriageEvent(listing_id=listing_id, decision="undo"))

        row = session.get(Triage, listing_id)
        if row is not None:
            if previous is None or previous.decision == "seen":
                row.seen = False
                row.interested = None
                row.classified_at = None
            else:
                row.seen = True
                row.interested = previous.decision
                row.classified_at = previous.created_at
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
        {"card": card, "mode": mode},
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
            "token": bulk_token(listings),
            "error": BULK_TOO_MANY.format(limit=MAX_BULK) if too_many else None,
        },
    )


@router.post(
    "/triagem/lote/aplicar",
    responses={400: {"description": INVALID_DECISION}},
)
# pylint: disable=too-many-branches
def bulk_apply(  # noqa: C901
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
    with session_scope(settings) as session:
        listings = list(session.scalars(bulk_statement(filters).limit(MAX_BULK + 1)))
        if token and token != bulk_token(listings):
            return templates.TemplateResponse(
                request,
                "bulk_confirm.html",
                {
                    "request": request,
                    "count": len(listings),
                    "decision": decision,
                    "decision_label": BULK_ACTIONS[decision],
                    "q": q,
                    "next_url": safe_next(next_url) or HOME_PATH,
                    "filters": filters,
                    "too_many": False,
                    "token": bulk_token(listings),
                    "error": "A lista mudou desde a prévia. Confirme novamente.",
                },
                status_code=409,
            )
        if len(listings) > MAX_BULK:
            return templates.TemplateResponse(
                request,
                "bulk_confirm.html",
                {
                    "request": request,
                    "count": len(listings),
                    "decision": decision,
                    "decision_label": BULK_ACTIONS[decision],
                    "q": q,
                    "next_url": safe_next(next_url) or HOME_PATH,
                    "filters": filters,
                    "too_many": True,
                    "token": bulk_token(listings),
                    "error": BULK_TOO_MANY.format(limit=MAX_BULK),
                },
                status_code=400,
            )
        existing_triage = {
            row.listing_id: row
            for row in session.scalars(
                select(Triage).where(Triage.listing_id.in_([listing.id for listing in listings]))
            )
        }
        for listing in listings:
            row = existing_triage.get(listing.id)
            if row is None:
                row = Triage(listing_id=listing.id)
                session.add(row)
            row.seen = True
            row.interested = decision
            row.classified_at = now
            row.updated_at = now
            session.add(TriageEvent(listing_id=listing.id, decision=decision, batch_id=batch_id))
    target = safe_next(next_url) or HOME_PATH
    return RedirectResponse(
        with_params(target, bulk=decision, count=len(listings), batch=batch_id), 303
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
