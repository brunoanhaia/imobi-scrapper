"""Listing detail and on-demand enrichment API."""

from __future__ import annotations

import logging
import re
from datetime import UTC, timedelta
from decimal import Decimal

import httpx2
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import or_, select

from ..backup import BackupManager
from ..config import Settings
from ..db import session_scope
from ..detail import DetailFetchError, fetch_detail
from ..models import Listing, ListingDetail, PriceHistory, Triage, utcnow
from ..querying import effective_group_key
from .common import (
    _timestamp,
    detail_payload,
    ensure_auth,
    listing_payload,
    safe_http_url,
    settings_of,
    triage_payload,
)

logger = logging.getLogger(__name__)
router = APIRouter()

DETAIL_TTL = timedelta(days=7)
DETAIL_RETRY = timedelta(minutes=10)
LISTING_NOT_FOUND = "imóvel não encontrado"


def _error_means_gone(error: str | None) -> bool:
    return bool(error) and re.search(r"(?:^|\s)HTTP (?:404|410)(?:\s|$)", error) is not None


def _as_aware(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _cached_verdict(session, listing: Listing, current: ListingDetail | None) -> bool | None:
    """Answer from the detail cache, or ``None`` when the page must be fetched again."""
    if current is None:
        return None
    age = utcnow() - _as_aware(current.fetched_at)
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
    if listing is not None and gone:
        listing.is_active = False
        listing.deactivated_reason = "http_gone"
        listing.link_checked_at = utcnow()


def _ensure_detail(settings: Settings, listing_id: int, client: httpx2.Client, backup: BackupManager) -> bool:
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


def _local_detail(session, listing: Listing, listing_id: int) -> dict:
    detail_row = session.get(ListingDetail, listing_id)
    photos = list(detail_row.photos) if detail_row and detail_row.photos else list(listing.photos or [])
    group: list[Listing] = []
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
    return {
        "detail_row": detail_row,
        "triage": session.get(Triage, listing_id),
        "photos": photos,
        "group": group,
        "history": history,
        "description": (detail_row.description if detail_row else None) or listing.description or "",
    }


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


def _ppm2(listing: Listing) -> str | None:
    area = listing.area_usable or listing.area_land or listing.area_total
    if listing.price is None or listing.price <= 0 or not area or area <= 0:
        return None
    return str((Decimal(listing.price) / Decimal(area)).quantize(Decimal("1")))


def _detail_response(
    listing: Listing,
    local: dict,
    *,
    gone: bool,
    enriched: bool,
    merge: tuple[str, list[Listing]] | None = None,
) -> dict:
    merge_search, targets = merge or ("", [])
    detail_row = local["detail_row"]
    return {
        "listing": listing_payload(listing),
        "triage": triage_payload(local["triage"]),
        "detail": detail_payload(detail_row),
        "photos": local["photos"],
        "group": [
            {
                "id": other.id,
                "source_id": other.source_id,
                "title": other.title,
                "price": str(other.price) if other.price is not None else None,
                "price_per_sqm": _ppm2(other),
                "area_usable": str(other.area_usable) if other.area_usable is not None else None,
                "url": safe_http_url(other.url),
            }
            for other in local["group"]
        ],
        "history": [
            {
                "seen_at": _timestamp(point.seen_at),
                "price": str(point.price) if point.price is not None else None,
            }
            for point in local["history"]
        ],
        "description": local["description"],
        "gone": gone,
        "enriched": enriched,
        "merge_search": merge_search,
        "merge_targets": [
            {
                "id": other.id,
                "title": other.title,
                "source_id": other.source_id,
            }
            for other in (targets or [])
        ],
    }


@router.get("/listings/{listing_id}", responses={404: {"description": LISTING_NOT_FOUND}})
def detail(listing_id: int, request: Request) -> dict:
    """Instant view: everything already stored locally, no external fetch."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        local = _local_detail(session, listing, listing_id)
        verdict = _cached_verdict(session, listing, local["detail_row"])
        return _detail_response(
            listing,
            local,
            gone=verdict is True or not listing.is_active,
            enriched=local["detail_row"] is not None,
        )


@router.get("/listings/{listing_id}/extra", responses={404: {"description": LISTING_NOT_FOUND}})
def detail_extra(listing_id: int, request: Request) -> dict:
    """Slow part, fetched separately so the detail page renders immediately."""
    ensure_auth(request)
    settings = settings_of(request)
    gone = _ensure_detail(settings, listing_id, request.app.state.detail_client, request.app.state.backup)
    search = (request.query_params.get("buscar") or "").strip()[:120]
    with session_scope(settings) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            raise HTTPException(status_code=404, detail=LISTING_NOT_FOUND)
        local = _local_detail(session, listing, listing_id)
        return _detail_response(
            listing,
            local,
            gone=gone or not listing.is_active,
            enriched=True,
            merge=(search, merge_targets(session, listing_id, search)),
        )
