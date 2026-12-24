"""Listing lists, deck and filter options API."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from fastapi import APIRouter, BackgroundTasks, Request
from sqlalchemy import select

from ..backup import BackupManager
from ..config import Settings
from ..db import session_scope
from ..health import banner_message, source_health
from ..links import PLAIN_HTTP_TYPES, apply_probe, link_is_fresh, probe_status
from ..models import Listing
from ..querying import Filters, _decimal_text
from ..web.queries import fetch_cards, fetch_deck, filter_options
from ..web.state import MAX_PAGE
from .common import ensure_auth, settings_of
from .saved_filters import default_query, list_saved

logger = logging.getLogger(__name__)
router = APIRouter()

LIST_MODES = {"novos", "yes", "maybe", "no", "todos"}

def _filters_payload(filters: Filters) -> dict:
    return {
        "min_price": _decimal_text(filters.min_price) if filters.min_price is not None else None,
        "max_price": _decimal_text(filters.max_price) if filters.max_price is not None else None,
        "bedrooms": filters.bedrooms,
        "parking": filters.parking,
        "area_min": _decimal_text(filters.area_min) if filters.area_min is not None else None,
        "land_min": _decimal_text(filters.land_min) if filters.land_min is not None else None,
        "max_ppm2": _decimal_text(filters.max_ppm2) if filters.max_ppm2 is not None else None,
        "property_type": filters.property_type,
        "source_id": filters.source_id,
        "q": filters.q,
        "neighborhoods": filters.neighborhoods,
        "new_only": filters.new_only,
        "has_drop": filters.has_drop,
        "complete_only": filters.complete_only,
        "is_empty": filters.is_empty,
    }


def _saved_payload(session) -> list[dict]:
    return [
        {"id": row.id, "name": row.name, "query": row.query, "is_default": row.is_default}
        for row in list_saved(session)
    ]


def _page_params(request: Request) -> tuple[int, int | None, str | None]:
    try:
        page = min(max(1, int(request.query_params.get("page") or 1)), MAX_PAGE)
    except (ValueError, OverflowError):
        page = 1
    try:
        before_id = int(request.query_params.get("before") or 0) or None
    except (ValueError, OverflowError):
        before_id = None
    cursor = request.query_params.get("cursor") or None
    return page, before_id, cursor


def _sort_for(mode: str, request: Request) -> str:
    requested = request.query_params.get("sort")
    if requested in {"recent", "price", "ppm2"}:
        return requested
    if requested:
        return "recent"
    return "recent" if mode in {"novos", "no", "todos"} else "price"


def _next_cursor(cards: list[dict], sort: str) -> str | None:
    if not cards or sort not in {"recent", "price", "ppm2"}:
        return None
    last = cards[-1]
    if sort == "recent":
        value = last["first_seen_at"].isoformat()
    else:
        value = last["price" if sort == "price" else "sort_ppm2"]
    token = "null" if value is None else str(value)
    cursor = ":".join((token, str(last["id"])))
    return cursor


@dataclass(frozen=True)
class _ListQuery:
    mode: str
    sort: str
    page: int
    before_id: int | None
    cursor: str | None
    explicit: set[str]
    partial: bool
    with_total: bool


def _list_query(request: Request) -> _ListQuery:
    mode = request.query_params.get("mode") or "novos"
    if mode not in LIST_MODES:
        mode = "novos"
    page, before_id, cursor = _page_params(request)
    partial = request.query_params.get("partial") == "1"
    return _ListQuery(
        mode=mode,
        sort=_sort_for(mode, request),
        page=page,
        before_id=before_id,
        cursor=cursor,
        explicit=set(request.query_params.keys()) - {"mode"},
        partial=partial,
        with_total=not partial and request.query_params.get("with_total") != "false",
    )


def _resolve_filters(session, request: Request, query: _ListQuery) -> tuple[Filters, bool]:
    filters = Filters.from_params(request.query_params)
    if query.mode == "novos" and not query.explicit:
        saved_default = default_query(session)
        if saved_default:
            return Filters.from_query_string(saved_default), True
    return filters, False


def _fetch_listing_page(session, filters: Filters, query: _ListQuery, settings):
    fetch_kwargs: dict = {
        "mode": query.mode,
        "page": query.page,
        "sort": query.sort,
        "with_total": query.with_total,
        "settings": settings,
    }
    if query.before_id is not None:
        fetch_kwargs["before_id"] = query.before_id
    if query.cursor:
        fetch_kwargs["cursor"] = query.cursor
    return fetch_cards(session, filters, **fetch_kwargs)


def _listing_extras(session, query: _ListQuery, settings):
    if query.partial:
        return {"neighborhoods": [], "sources": []}, [], ""
    options = filter_options(session)
    saved = _saved_payload(session)
    health_banner = banner_message(source_health(session, settings))
    return options, saved, health_banner


@router.get("/listings")
def listings(request: Request) -> dict:
    """Paginated listing cards for one triage mode."""
    ensure_auth(request)
    settings = settings_of(request)
    query = _list_query(request)
    with session_scope(settings) as session:
        filters, load_default = _resolve_filters(session, request, query)
        cards, has_next, total = _fetch_listing_page(session, filters, query, settings)
        options, saved, health_banner = _listing_extras(session, query, settings)
    return {
        "mode": query.mode,
        "sort": query.sort,
        "cards": cards,
        "has_next": has_next and query.page < MAX_PAGE,
        "total": total,
        "page": query.page,
        "next_cursor": _next_cursor(cards, query.sort) if has_next else None,
        "query": filters.as_query(),
        "filters": _filters_payload(filters),
        "options": options,
        "saved_filters": saved,
        "health_banner": health_banner,
        "applied_default": load_default,
    }


@router.get("/filters/options")
def options(request: Request) -> dict:
    """Filter dropdown values and saved filters."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        return {
            "options": filter_options(session),
            "saved_filters": _saved_payload(session),
        }


@router.get("/deck")
def deck(request: Request, background: BackgroundTasks) -> dict:
    """Discover deck: up to three cards, one per effective listing group."""
    ensure_auth(request)
    settings = settings_of(request)
    filters = Filters.from_params(request.query_params)
    with session_scope(settings) as session:
        cards, total = fetch_deck(session, filters, settings=settings)
        options = filter_options(session)
        health_banner = banner_message(source_health(session, settings))
    if cards:
        background.add_task(
                _revalidate_off_request,
                settings,
                cards[0]["id"],
                request.app.state.backup,
                request.app.state.link_client,
            )
    return {
        "mode": "deck",
        "cards": cards,
        "total": total,
        "query": filters.as_query(),
        "filters": _filters_payload(filters),
        "options": options,
        "health_banner": health_banner,
    }


def _listing_lock(listing_id: int):
    """Select a listing for update without locking its nullable ``triage`` outer join."""
    return select(Listing).where(Listing.id == listing_id).with_for_update(of=Listing)


def _revalidate_off_request(
    settings: Settings,
    listing_id: int,
    backup: BackupManager,
    client=None,
) -> None:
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

        status = probe_status(identity[0], settings, client=client, nonblocking=True)

        # Hold the restore guard until the result transaction has committed.
        with backup.without_restore(), session_scope(settings) as session:
            if backup.generation != generation:
                logger.info("discarding link check for listing %s: database was restored", listing_id)
                return
            listing = session.scalar(_listing_lock(listing_id))
            if listing is None:
                return
            if (listing.url, listing.source_id, listing.external_id) != identity:
                logger.debug("discarding link check for listing %s: listing changed", listing_id)
                return
            apply_probe(session, listing, status)
    except Exception:  # noqa: BLE001 - the response was already sent; just log it
        logger.warning("link revalidation failed for listing %s", listing_id, exc_info=True)
