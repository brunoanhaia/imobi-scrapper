"""Read-only reports over the collected data."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Listing, Source
from .querying import effective_group_key


@dataclass
class DuplicateGroup:
    group_key: str
    listings: list[Listing]

    @property
    def sources(self) -> list[str]:
        return sorted({listing.source_id for listing in self.listings})

    def describe(self) -> str:
        if not self.listings:
            return "grupo vazio"
        first = self.listings[0]
        prices = sorted(
            {Decimal(listing.price) for listing in self.listings if listing.price is not None}
        )
        price_text = " / ".join(f"{price:,.0f}".replace(",", ".") for price in prices) or "?"
        return (
            f"{first.neighborhood} · {first.property_type or '?'} · "
            f"{first.area_usable or first.area_land or first.area_total or '?'} m² · "
            f"R$ {price_text} · {', '.join(self.sources)}"
        )


def find_cross_source_groups(
    session: Session,
    min_sources: int = 2,
    limit: int = 50,
) -> list[DuplicateGroup]:
    """Listings sharing a ``group_key`` across at least ``min_sources`` distinct sources."""
    keys = session.execute(
        select(effective_group_key())
        .where(effective_group_key().is_not(None), Listing.is_active.is_(True))
        .group_by(effective_group_key())
        .having(func.count(func.distinct(Listing.source_id)) >= min_sources)
        .order_by(func.count(func.distinct(Listing.source_id)).desc())
        .limit(limit)
    ).scalars()

    key_list = list(keys)
    if not key_list:
        return []
    rows = session.scalars(
        select(Listing)
        .where(effective_group_key().in_(key_list), Listing.is_active.is_(True))
        .order_by(Listing.price)
    ).all()
    grouped: dict[str, list[Listing]] = {}
    for listing in rows:
        grouped.setdefault(listing.group_key_override or listing.group_key, []).append(listing)
    return [
        DuplicateGroup(group_key=key, listings=grouped[key])
        for key in key_list
        if key in grouped
    ]


def source_summary(session: Session) -> list[dict]:
    rows = session.execute(
        select(
            Listing.source_id,
            func.count(Listing.id),
            func.count(Listing.area_land),
            func.count(effective_group_key()),
        )
        .where(Listing.is_active.is_(True))
        .group_by(Listing.source_id)
        .order_by(Listing.source_id)
    ).all()
    by_id = {
        source_id: {
            "source_id": source_id,
            "total": total,
            "with_land_area": with_land,
            "grouped": grouped,
        }
        for source_id, total, with_land, grouped in rows
    }
    result = []
    for source in session.scalars(select(Source).order_by(Source.id)):
        entry = by_id.pop(source.id, None) or {
            "source_id": source.id,
            "total": 0,
            "with_land_area": 0,
            "grouped": 0,
        }
        entry["name"] = source.name
        result.append(entry)
    result.extend({"name": source_id, **entry} for source_id, entry in by_id.items())
    return result
