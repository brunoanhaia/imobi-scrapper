"""One-off data repair for URLs stored before relative paths were normalized."""

from __future__ import annotations

from sqlalchemy import select

from .config import Settings
from .db import session_scope
from .models import Listing, Source
from .normalize import absolute_url


def repair_relative_urls(settings: Settings, dry_run: bool = False) -> dict[str, int]:
    """Make stored listing/image URLs absolute using each source host."""
    stats = {"listings": 0, "photos": 0}
    with session_scope(settings) as session:
        hosts = {
            source.id: str((source.config or {}).get("host") or "")
            for source in session.scalars(select(Source))
        }
        for listing in session.scalars(select(Listing).order_by(Listing.id)):
            host = hosts.get(listing.source_id, "")
            if not host:
                continue
            url = absolute_url(host, listing.url)
            photos = [
                fixed
                for photo in (listing.photos or [])
                if (fixed := absolute_url(host, photo))
            ]
            large = absolute_url(host, listing.photo_large) or (
                photos[0] if photos else None
            )
            changed = False
            if url and url != listing.url:
                listing.url = url
                changed = True
            if photos != (listing.photos or []):
                listing.photos = photos
                changed = True
            if large and large != listing.photo_large:
                listing.photo_large = large
                changed = True
            if changed:
                stats["listings"] += 1
                stats["photos"] += len(photos)
        if dry_run:
            session.rollback()
    return stats
