"""Neighborhood market metrics used by the deal badges."""

from __future__ import annotations

import statistics
import threading
import time
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import Settings
from .models import Listing, utcnow

_TTL_SECONDS = 300.0
_cache: dict[tuple[str, str, int, int], tuple[float, dict[str, Decimal]]] = {}
_lock = threading.Lock()


def _median(values: list[Decimal]) -> Decimal:
    return Decimal(statistics.median(values))


def _values(
    session: Session, names: set[str], cutoff, area
) -> dict[str, list[Decimal]]:
    rows = session.execute(
        select(Listing.neighborhood, Listing.price, area)
        .where(
            Listing.is_active.is_(True),
            Listing.neighborhood.in_(names),
            Listing.price.is_not(None),
            area.is_not(None),
            area > 0,
            Listing.last_seen_at >= cutoff,
        )
    ).all()
    grouped: dict[str, list[Decimal]] = {}
    for neighborhood, price, area_value in rows:
        if neighborhood and price and area_value:
            grouped.setdefault(neighborhood, []).append(Decimal(price) / Decimal(area_value))
    return grouped


def _cache_key(session: Session, names: set[str], window_days: int, min_sample: int):
    return (str(session.get_bind().url), "|".join(sorted(names)), window_days, min_sample)


def medians(
    session: Session, neighborhoods: set[str], settings: Settings
) -> dict[str, Decimal]:
    """Return the median R$/m² for each neighborhood with enough recent samples."""
    names = {name for name in neighborhoods if name}
    if not names:
        return {}
    window_days = int(getattr(settings, "market_window_days", 90))
    min_sample = int(getattr(settings, "market_min_sample", 5))
    key = _cache_key(session, names, window_days, min_sample)
    now = time.monotonic()
    with _lock:
        cached = _cache.get(key)
        if cached and now - cached[0] < _TTL_SECONDS:
            return cached[1]

    area = func.coalesce(Listing.area_usable, Listing.area_land, Listing.area_total)
    grouped = _values(session, names, utcnow() - timedelta(days=window_days), area)
    result = {
        name: _median(values).quantize(Decimal("1"))
        for name, values in grouped.items()
        if len(values) >= min_sample
    }
    if result:
        with _lock:
            _cache[key] = (now, result)
    return result


def for_listing(session: Session, listing: Listing, settings: Settings) -> Decimal | None:
    """Return the neighborhood median for one listing, if available."""
    if not listing.neighborhood:
        return None
    return medians(session, {listing.neighborhood}, settings).get(listing.neighborhood)


def delta_percent(listing: Listing, median: Decimal | None) -> Decimal | None:
    """How far the listing's R$/m² is from the neighborhood median (negative = cheaper)."""
    if not median or not listing.price:
        return None
    area = listing.area_usable or listing.area_land or listing.area_total
    if not area:
        return None
    ppm2 = Decimal(listing.price) / Decimal(area)
    return ((ppm2 - median) / median * 100).quantize(Decimal("0.1"))
