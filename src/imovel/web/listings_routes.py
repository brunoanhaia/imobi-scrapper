"""Listing and deck routes."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from ..backup import BackupManager
from ..config import Settings
from ..db import session_scope
from ..health import banner_message, source_health
from ..insights import for_listing as insights_for_listing
from ..links import PLAIN_HTTP_TYPES, apply_probe, link_is_fresh, probe_status
from ..market import for_listing as market_for_listing
from ..models import Listing, Triage
from .common import ensure_auth, settings_of, templates
from .queries import (
    Filters,
    card_payload,
    fetch_cards,
    fetch_deck,
    filter_options,
    sources_count,
)
from .saved_filters import default_query, list_saved
from .state import BULK_ACTIONS, BULK_DECISIONS, MAX_PAGE

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/", include_in_schema=False)
def home() -> Response:
    return RedirectResponse("/novos")


def _page_params(request: Request) -> tuple[int, int | None, str | None, bool]:
    try:
        page = min(max(1, int(request.query_params.get("page") or 1)), MAX_PAGE)
    except (ValueError, OverflowError):
        page = 1
    try:
        before_id = int(request.query_params.get("before") or 0) or None
    except (ValueError, OverflowError):
        before_id = None
    cursor = request.query_params.get("cursor")
    partial = request.headers.get("HX-Request") == "true"
    return page, before_id, cursor, partial


@dataclass(frozen=True)
class _ListSpec:
    mode: str
    sort: str
    title: str


def _list_data(session, request: Request, filters, settings, spec: _ListSpec) -> tuple[dict, int, bool]:
    page, before_id, cursor, partial = _page_params(request)
    fetch_kwargs = {
        "mode": spec.mode,
        "page": page,
        "sort": spec.sort,
        "with_total": not partial,
        "settings": settings,
    }
    if before_id is not None:
        fetch_kwargs["before_id"] = before_id
    if cursor:
        fetch_kwargs["cursor"] = cursor
    cards, has_next, total = fetch_cards(session, filters, **fetch_kwargs)
    data = {
        "cards": cards,
        "has_next": has_next,
        "total": total,
        "options": {"neighborhoods": [], "sources": []} if partial else filter_options(session),
        "saved_filters": list_saved(session),
        "health_banner": banner_message(source_health(session, settings)),
    }
    return data, page, partial


def _next_url(request: Request, cards: list[dict], query: str, spec: _ListSpec, page: int) -> str:
    if spec.sort == "recent" and cards:
        parts = (query, f"sort={spec.sort}", f"before={cards[-1]['id']}")
    elif spec.sort in {"price", "ppm2"} and cards:
        value = cards[-1].get("price" if spec.sort == "price" else "price_per_sqm")
        token = "null" if value is None else str(value)
        parts = (query, f"sort={spec.sort}", f"cursor={token}:{cards[-1]['id']}")
    else:
        parts = (query, f"sort={spec.sort}", f"page={page + 1}")
    url = f"{request.url.path}?{'&'.join(part for part in parts if part)}"
    return url


def _bulk_state(request: Request) -> dict:
    bulk = request.query_params.get("bulk")
    bulk = bulk if bulk in BULK_DECISIONS else None
    count = request.query_params.get("count")
    undo = request.query_params.get("bulk_undo")
    return {
        "bulk": bulk,
        "bulk_count": int(count) if count and count.isdigit() else 0,
        "bulk_batch": request.query_params.get("batch") if bulk else None,
        "bulk_undo": int(undo) if undo and undo.isdigit() else None,
        "bulk_action": BULK_ACTIONS.get(bulk) if bulk else None,
    }


def _list_page(request: Request, mode: str, title: str, sort: str) -> Response:
    ensure_auth(request)
    settings = settings_of(request)
    filters = Filters.from_params(request.query_params)
    spec = _ListSpec(mode=mode, sort=sort, title=title)
    with session_scope(settings) as session:
        data, page, partial = _list_data(session, request, filters, settings, spec)
    query = filters.as_query()
    context = {
        "request": request,
        **data,
        "has_next": data["has_next"] and page < MAX_PAGE,
        "next_url": _next_url(request, data["cards"], query, spec, page),
        "mode": spec.mode,
        "sort": spec.sort,
        "filters": filters,
        "query": query,
        "title": spec.title,
        "current_url": f"{request.url.path}?{'&'.join(part for part in (query, f'sort={sort}') if part)}",
        **_bulk_state(request),
        "export_scope": {"novos": "novos", "yes": "yes", "maybe": "maybe", "no": "no"}.get(
            mode, "todos"
        ),
    }
    template = "partials/cards.html" if partial else "list.html"
    return templates.TemplateResponse(request, template, context)


@router.get("/novos", response_class=HTMLResponse)
def novos(request: Request) -> Response:
    ensure_auth(request)
    # An explicit query (including ?limpar=1) suppresses the saved default.
    if not request.query_params:
        settings = settings_of(request)
        with session_scope(settings) as session:
            query = default_query(session)
        if query:
            return RedirectResponse(f"/novos?{query}", status_code=303)
    sort = request.query_params.get("sort") or "recent"
    return _list_page(request, "novos", "Novos", sort)


@router.get("/interessados", response_class=HTMLResponse)
def interessados(request: Request) -> Response:
    sort = request.query_params.get("sort") or "price"
    return _list_page(request, "yes", "Interessados", sort)


@router.get("/talvez", response_class=HTMLResponse)
def talvez(request: Request) -> Response:
    sort = request.query_params.get("sort") or "price"
    return _list_page(request, "maybe", "Talvez", sort)


@router.get("/descartados", response_class=HTMLResponse)
def descartados(request: Request) -> Response:
    sort = request.query_params.get("sort") or "recent"
    return _list_page(request, "no", "Descartados", sort)


@router.get("/deck", response_class=HTMLResponse)
def deck(request: Request, background: BackgroundTasks) -> Response:
    ensure_auth(request)
    settings = settings_of(request)
    filters = Filters.from_params(request.query_params)
    flash = request.query_params.get("flash")
    failed_id = request.query_params.get("card")
    decided_id = request.query_params.get("decided")
    if failed_id is not None and not (failed_id.isdigit() and len(failed_id) <= 18):
        failed_id = None
    if decided_id is not None and not (decided_id.isdigit() and len(decided_id) <= 18):
        decided_id = None

    with session_scope(settings) as session:
        cards, total = fetch_deck(session, filters, settings=settings)
        cards = _with_failed(session, cards, flash, failed_id, settings)
        options = filter_options(session)
        health_banner = banner_message(source_health(session, settings))

    # The link check runs after the response, so a slow portal never blocks the deck.
    if cards:
        background.add_task(
            _revalidate_off_request, settings, cards[0]["id"], request.app.state.backup
        )

    query = filters.as_query()
    return templates.TemplateResponse(
        request,
        "deck.html",
        {
            "request": request,
            "cards": cards,
            "total": total,
            "mode": "deck",
            "filters": filters,
            "query": query,
            "next_url": f"/deck?{query}" if query else "/deck",
            "options": options,
            "health_banner": health_banner,
            "flash": flash,
            "failed_card_id": failed_id,
            "decided_id": decided_id,
        },
    )


def _listing_lock(listing_id: int):
    """Select a listing for update without locking its nullable ``triage`` outer join.

    ``Listing.triage`` is eager-loaded with ``lazy="joined"``; a bare ``FOR UPDATE`` then
    reaches the nullable side of the LEFT OUTER JOIN and PostgreSQL rejects it, so name the
    locked table explicitly.
    """
    return select(Listing).where(Listing.id == listing_id).with_for_update(of=Listing)


def _revalidate_off_request(settings: Settings, listing_id: int, backup: BackupManager) -> None:
    """Re-check the top card's link without holding a database session during the fetch."""
    try:
        with backup.without_restore(), session_scope(settings) as session:
            generation = backup.generation
            listing = session.get(Listing, listing_id)
            if listing is None or link_is_fresh(listing):
                return
            if listing.source is None or listing.source.type not in PLAIN_HTTP_TYPES:
                return
            identity = (listing.url, listing.source_id, listing.external_id)

        status = probe_status(identity[0], settings)

        # Hold the restore guard until the result transaction has committed.
        with backup.without_restore(), session_scope(settings) as session:
            if backup.generation != generation:
                logger.info(
                    "discarding link check for listing %s: database was restored", listing_id
                )
                return
            listing = session.scalar(_listing_lock(listing_id))
            if listing is None:
                return
            # A restore may reuse the same integer id for a different listing; never apply a
            # result fetched for the old URL to its replacement.
            if (listing.url, listing.source_id, listing.external_id) != identity:
                logger.debug("discarding link check for listing %s: listing changed", listing_id)
                return
            apply_probe(session, listing, status)
    except Exception:  # noqa: BLE001 - the response was already sent; just log it
        logger.warning("link revalidation failed for listing %s", listing_id, exc_info=True)




def _with_failed(
    session, cards: list[dict], flash: str | None, failed_id: str | None, settings: Settings
) -> list[dict]:
    """Bring the card that rejected a decision back to the top, so the user can retry."""
    if not (flash == "error" and failed_id and failed_id.isdigit()):
        return cards
    failed = session.get(Listing, int(failed_id))
    if failed is None:
        return cards
    payload = card_payload(
        failed,
        session.get(Triage, failed.id),
        sources_count(session, failed),
        insight=insights_for_listing(session, failed, settings),
        median=market_for_listing(session, failed, settings),
    )
    return ([payload] + [card for card in cards if card["id"] != payload["id"]])[:3]
