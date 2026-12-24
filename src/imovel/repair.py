"""One-off data repair for URLs stored before relative paths were normalized."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .db import session_scope
from .models import Listing, ListingDetail, Source
from .normalize import absolute_image_url, absolute_url


def _source_hosts(session: Session) -> dict[str, str]:
    """Map every source id to the host used to resolve its relative URLs."""
    return {
        source.id: str((source.config or {}).get("host") or "")
        for source in session.scalars(select(Source))
    }


def _resolved_urls(host: str, listing: Listing) -> tuple[str | None, list[str], str | None]:
    """Resolve the listing URL, its photos and the cover photo against ``host``."""
    photos = [
        fixed for photo in (listing.photos or []) if (fixed := absolute_image_url(host, photo))
    ]
    cover = absolute_image_url(host, listing.photo_large) or (photos[0] if photos else None)
    return absolute_url(host, listing.url), photos, cover


def _apply(listing: Listing, url: str | None, photos: list[str], cover: str | None) -> bool:
    """Persist the resolved values, returning whether the row changed."""
    changed = False
    if url and url != listing.url:
        listing.url = url
        changed = True
    if photos != (listing.photos or []):
        listing.photos = photos
        changed = True
    if cover != listing.photo_large:
        listing.photo_large = cover
        changed = True
    return changed


def _repaired_photo_count(before: list[str], host: str) -> int:
    """Count only photo URLs that were actually rewritten to an absolute URL."""
    return sum(
        1
        for photo in before
        if (fixed := absolute_image_url(host, photo)) and fixed != photo
    )


def _repair_listing(listing: Listing, host: str, stats: dict[str, int]) -> None:
    before = list(listing.photos or [])
    url, photos, cover = _resolved_urls(host, listing)
    if _apply(listing, url, photos, cover):
        stats["listings"] += 1
    stats["photos"] += _repaired_photo_count(before, host)


def _repair_detail(detail: ListingDetail, host: str, stats: dict[str, int]) -> None:
    before = list(detail.photos or [])
    detail.photos = [
        fixed
        for photo in (detail.photos or [])
        if (fixed := absolute_image_url(host, photo))
    ]
    stats["photos"] += _repaired_photo_count(before, host)


def repair_relative_urls(settings: Settings, dry_run: bool = False) -> dict[str, int]:
    """Make stored listing/image URLs absolute using each source host."""
    stats = {"listings": 0, "photos": 0}
    with session_scope(settings) as session:
        hosts = _source_hosts(session)
        statement = select(Listing).order_by(Listing.id).execution_options(yield_per=500)
        for listing in session.scalars(statement):
            host = hosts.get(listing.source_id, "")
            if host:
                _repair_listing(listing, host, stats)
        detail_statement = (
            select(ListingDetail).order_by(ListingDetail.listing_id).execution_options(yield_per=500)
        )
        for detail in session.scalars(detail_statement):
            listing = session.get(Listing, detail.listing_id)
            host = hosts.get(listing.source_id, "") if listing is not None else ""
            if host:
                _repair_detail(detail, host, stats)
        if dry_run:
            session.rollback()
    return stats
