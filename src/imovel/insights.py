"""Derived signals shown on listing cards: novelty, price drops, staleness and gaps."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .models import Listing, PriceHistory, utcnow


@dataclass(frozen=True)
class CardInsights:
    """Cheap, per-card flags computed from data already stored locally."""

    is_new: bool = False
    price_drop: Decimal | None = None
    previous_price: Decimal | None = None
    is_stale: bool = False
    missing: tuple[str, ...] = field(default_factory=tuple)

    @property
    def has_missing(self) -> bool:
        return bool(self.missing)


def price_drops(session: Session, listing_ids: list[int]) -> dict[int, tuple[Decimal, Decimal]]:
    """Return ``{listing_id: (previous, current)}`` for the latest observed drop."""
    ids = [listing_id for listing_id in listing_ids if listing_id is not None]
    if not ids:
        return {}
    rows = session.execute(
        select(
            PriceHistory.listing_id,
            PriceHistory.price,
            PriceHistory.seen_at,
            PriceHistory.id,
        )
        .where(PriceHistory.listing_id.in_(ids), PriceHistory.price.is_not(None))
        .order_by(PriceHistory.listing_id, PriceHistory.seen_at.desc(), PriceHistory.id.desc())
    ).all()
    latest: dict[int, list[Decimal]] = {}
    for listing_id, price, _seen_at, _row_id in rows:
        prices = latest.setdefault(listing_id, [])
        if len(prices) < 2 and price is not None:
            prices.append(Decimal(price))
    drops: dict[int, tuple[Decimal, Decimal]] = {}
    for listing_id, prices in latest.items():
        # ``prices`` is newest first; a drop means the previous (older) price was higher.
        if len(prices) == 2 and prices[1] > prices[0]:
            drops[listing_id] = (prices[1], prices[0])
    return drops


def _is_meaningful_drop(previous: Decimal, current: Decimal, settings: Settings) -> bool:
    absolute = previous - current
    if absolute <= 0:
        return False
    minimum_abs = Decimal(str(getattr(settings, "price_drop_min_abs", 1000)))
    minimum_pct = Decimal(str(getattr(settings, "price_drop_min_pct", 1.0)))
    percent = (absolute / previous) * 100 if previous else Decimal(0)
    return absolute >= minimum_abs or percent >= minimum_pct


def _missing_fields(listing: Listing) -> tuple[str, ...]:
    missing: list[str] = []
    if not listing.photos and not listing.photo_large:
        missing.append("foto")
    if not (listing.area_usable or listing.area_land or listing.area_total):
        missing.append("área")
    if listing.price is None:
        missing.append("preço")
    if listing.bedrooms is None:
        missing.append("quartos")
    return tuple(missing)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def build(
    listings: list[Listing],
    settings: Settings,
    drops: dict[int, tuple[Decimal, Decimal]] | None = None,
    now: datetime | None = None,
) -> dict[int, CardInsights]:
    """Build the insight map for a page of listings in one pass."""
    now = now or utcnow()
    new_cutoff = now - timedelta(hours=int(getattr(settings, "new_listing_hours", 48)))
    stale_cutoff = now - timedelta(days=int(getattr(settings, "stale_listing_days", 14)))
    result: dict[int, CardInsights] = {}
    for listing in listings:
        drop = drops.get(listing.id) if drops else None
        meaningful = bool(drop and _is_meaningful_drop(drop[0], drop[1], settings))
        result[listing.id] = CardInsights(
            is_new=bool(_aware(listing.first_seen_at) and _aware(listing.first_seen_at) >= new_cutoff),
            price_drop=(drop[0] - drop[1]) if meaningful else None,
            previous_price=drop[0] if meaningful else None,
            is_stale=bool(_aware(listing.last_seen_at) and _aware(listing.last_seen_at) < stale_cutoff),
            missing=_missing_fields(listing),
        )
    return result


def for_listing(session: Session, listing: Listing, settings: Settings) -> CardInsights:
    """Convenience wrapper for single-listing call sites (detail/undo)."""
    return build([listing], settings, price_drops(session, [listing.id]))[listing.id]
