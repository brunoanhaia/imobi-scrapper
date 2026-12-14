"""Listing detail page and its on-demand enrichment."""

from __future__ import annotations

import logging
import re
from datetime import UTC, timedelta

import httpx2
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select

from ..backup import BackupManager
from ..config import Settings
from ..db import session_scope
from ..detail import DetailFetchError, fetch_detail
from ..models import Listing, ListingDetail, PriceHistory, Triage, utcnow
from ..querying import effective_group_key
from .common import ensure_auth, settings_of, templates
from .groups import merge_targets
from .state import LISTING_NOT_FOUND

logger = logging.getLogger(__name__)
router = APIRouter()

DETAIL_TTL = timedelta(days=7)
DETAIL_RETRY = timedelta(minutes=10)


def _error_means_gone(error: str | None) -> bool:
    return bool(error) and re.search(r"(?:^|\s)HTTP (?:404|410)(?:\s|$)", error) is not None


def _cached_verdict(session, listing: Listing, current: ListingDetail | None) -> bool | None:
    """Answer from the detail cache, or ``None`` when the page must be fetched again."""
    if current is None:
        return None
    age = utcnow() - _as_aware(current.fetched_at)
    # A cached success is trusted for a week; a cached failure is retried in 10 minutes.
    ttl = DETAIL_TTL if not current.error else DETAIL_RETRY
    if age >= ttl:
        return None
    if _error_means_gone(current.error) and listing.is_active:
        listing.is_active = False
        listing.deactivated_reason = "http_gone"
        session.flush()
    return not listing.is_active


def _fetch_detail_safely(url: str, settings: Settings, listing_id: int, client: httpx2.Client):
    try:
        return fetch_detail(url, settings, client=client), None, False
    except DetailFetchError as exc:
        gone = exc.status in {404, 410}
        logger.info(
            "detail %s for listing %s (HTTP %s)",
            "gone" if gone else "failed",
            listing_id,
            exc.status,
        )
        return None, str(exc)[:500], gone
    except Exception as exc:  # noqa: BLE001 - detail is a nice-to-have
        # Listing URLs are untrusted; keep them out of the logs.
        logger.warning("detail fetch failed for listing %s: %s", listing_id, type(exc).__name__)
        return None, f"{type(exc).__name__}: {exc}"[:500], False


def _store_detail(session, listing_id: int, info, error: str | None, gone: bool) -> None:
    row = session.get(ListingDetail, listing_id)
    if row is None:
        row = ListingDetail(listing_id=listing_id)
        session.add(row)
    if info is not None:
        row.title = info.title
        row.description = info.description
        row.photos = info.photos
        row.condo_fee = info.condo_fee or row.condo_fee
        row.iptu = info.iptu or row.iptu
        row.area_land = info.area_land or row.area_land
        row.error = None
    else:
        row.error = error
    row.fetched_at = utcnow()

    listing = session.get(Listing, listing_id)
    if listing is not None:
        if gone:
            listing.is_active = False
            listing.deactivated_reason = "http_gone"
            listing.link_checked_at = utcnow()
        elif info is not None:
            listing.is_active = True
            listing.deactivated_reason = None


def _ensure_detail(
    settings: Settings, listing_id: int, client: httpx2.Client, backup: BackupManager
) -> bool:
    """Fetch the listing page once (7-day TTL); return True when the listing is gone."""
    with backup.without_restore(), session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return False
        verdict = _cached_verdict(session, listing, session.get(ListingDetail, listing_id))
        if verdict is not None:
            return verdict
        url = listing.url
        identity = (listing.url, listing.source_id, listing.external_id)
        generation = backup.generation

    info, error, gone = _fetch_detail_safely(url, settings, listing_id, client)

    with backup.without_restore(), session_scope(settings) as session:
        if backup.generation != generation:
            return False
        listing = session.get(Listing, listing_id)
        if listing is None or (listing.url, listing.source_id, listing.external_id) != identity:
            return False
        _store_detail(session, listing_id, info, error, gone)
    return gone


def _as_aware(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


@router.get(
    "/imovel/{listing_id}",
    response_class=HTMLResponse,
    responses={404: {"description": LISTING_NOT_FOUND}},
)
# pylint: disable=too-many-branches,too-many-locals,too-many-statements
def detail(listing_id: int, request: Request) -> Response:  # noqa: C901
    """Instant view: everything already stored locally, no external fetch."""
    ensure_auth(request)
    settings = settings_of(request)

    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        detail_row = session.get(ListingDetail, listing_id)
        verdict = _cached_verdict(session, listing, detail_row)
        triage_row = session.get(Triage, listing_id)
        photos = list(detail_row.photos) if detail_row and detail_row.photos else list(
            listing.photos or []
        )
        group = []
        key = listing.group_key_override or listing.group_key
        if key:
            group = list(
                session.scalars(
                    select(Listing)
                    .where(
                        effective_group_key() == key,
                        Listing.is_active.is_(True),
                        Listing.id != listing.id,
                    )
                    .order_by(Listing.price.asc().nulls_last())
                )
            )
        history = list(
            session.scalars(
                select(PriceHistory)
                .where(PriceHistory.listing_id == listing_id)
                .order_by(PriceHistory.seen_at, PriceHistory.id)
            )
        )
        description = (detail_row.description if detail_row else None) or listing.description or ""
        context = {
            "request": request,
            "listing": listing,
            "detail": detail_row,
            "triage": triage_row,
            "photos": photos,
            "group": group,
            "history": history,
            "description": description,
            "gone": verdict is True or not listing.is_active,
            "enriched": detail_row is not None,
        }

    return templates.TemplateResponse(request, "detail.html", context)


@router.get(
    "/imovel/{listing_id}/extra",
    response_class=HTMLResponse,
    responses={404: {"description": LISTING_NOT_FOUND}},
)
# pylint: disable=too-many-branches,too-many-locals,too-many-statements
def detail_extra(listing_id: int, request: Request) -> Response:  # noqa: C901
    """Slow part, fetched in its own request so the page above renders immediately."""
    ensure_auth(request)
    settings = settings_of(request)
    gone = _ensure_detail(
        settings, listing_id, request.app.state.detail_client, request.app.state.backup
    )

    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        detail_row = session.get(ListingDetail, listing_id)
        triage_row = session.get(Triage, listing_id)

        photos = list(detail_row.photos) if detail_row and detail_row.photos else list(
            listing.photos or []
        )
        group = []
        key = listing.group_key_override or listing.group_key
        if key:
            group = list(
                session.scalars(
                    select(Listing)
                    .where(
                        effective_group_key() == key,
                        Listing.is_active.is_(True),
                        Listing.id != listing.id,
                    )
                    .order_by(Listing.price.asc().nulls_last())
                )
            )
        history = list(
            session.scalars(
                select(PriceHistory)
                .where(PriceHistory.listing_id == listing_id)
                .order_by(PriceHistory.seen_at, PriceHistory.id)
            )
        )

        merge_search = request.query_params.get("mesclar_busca", "").strip()[:120]
        context = {
            "request": request,
            "listing": listing,
            "detail": detail_row,
            "triage": triage_row,
            "photos": photos,
            "group": group,
            "merge_search": merge_search,
            "merge_targets": merge_targets(session, listing_id, merge_search),
            "history": history,
            "description": (detail_row.description if detail_row else None)
            or listing.description
            or "",
            "gone": gone or not listing.is_active,
            "enriched": True,
        }

    return templates.TemplateResponse(request, "partials/detail_extra.html", context)
