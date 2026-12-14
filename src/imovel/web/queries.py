"""Queries and view models for the triage interface (list and deck)."""

from __future__ import annotations

import threading
import time
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from sqlalchemy import Float, and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..config import Settings
from ..insights import CardInsights, price_drops
from ..insights import build as build_insights
from ..market import delta_percent, medians
from ..models import Listing, Triage
from ..normalize import absolute_image_url
from ..querying import Filters, _apply_filters, _deck_scope, _unseen, effective_group_key

PAGE_SIZE = 20
DECK_SIZE = 3
PLACEHOLDER = "/static/placeholder.svg"
OPTIONS_TTL_SECONDS = 30.0
_options_cache: dict[str, tuple[float, dict]] = {}
_options_lock = threading.Lock()

def invalidate_options_cache() -> None:
    """Drop the filter dropdown cache after a restore."""
    with _options_lock:
        _options_cache.clear()


def _card_statement(filters: Filters, *, include_inactive: bool = False):
    statement = (
        select(Listing, Triage)
        .options(selectinload(Listing.source))
        .outerjoin(Triage, Triage.listing_id == Listing.id)
    )
    if not include_inactive:
        statement = statement.where(Listing.is_active.is_(True))
    return _apply_filters(statement, filters)


def sources_count(session: Session, listing: Listing) -> int:
    """Distinct active sources advertising the same group, for a single card."""
    key = listing.group_key_override or listing.group_key
    if not key:
        return 1
    count = session.scalar(
        select(func.count(func.distinct(Listing.source_id))).where(
            func.coalesce(Listing.group_key_override, Listing.group_key) == key,
            Listing.is_active.is_(True),
        )
    )
    return count or 1


def _sources_counts(session: Session, group_keys: set[str | None]) -> dict[str, int]:
    """Distinct active sources per group key, in one query for the whole page."""
    keys = {key for key in group_keys if key}
    if not keys:
        return {}
    rows = session.execute(
        select(effective_group_key(), func.count(func.distinct(Listing.source_id)))
        .where(effective_group_key().in_(keys), Listing.is_active.is_(True))
        .group_by(effective_group_key())
    ).all()
    return dict(rows)


def _ppm2_expression():
    area = func.coalesce(Listing.area_usable, Listing.area_land, Listing.area_total)
    return Listing.price / func.nullif(func.cast(area, Float), 0.0)


def _order(statement, sort: str):
    # The id tie-breaker keeps equal prices/ratios stable across pages; without it Postgres
    # may return the same row twice (or skip one) when the page boundary falls on a tie.
    if sort == "price":
        return statement.order_by(Listing.price.asc().nulls_last(), Listing.id.desc())
    if sort == "ppm2":
        return statement.order_by(_ppm2_expression().asc().nulls_last(), Listing.id.desc())
    return statement.order_by(Listing.first_seen_at.desc(), Listing.id.desc())


def _split_cursor(cursor: str) -> tuple[Decimal | None, int] | None:
    try:
        raw_value, raw_id = cursor.rsplit(":", 1)
        value = None if raw_value == "null" else Decimal(raw_value)
        return value, int(raw_id)
    except (InvalidOperation, ValueError):
        return None


def _apply_cursor(statement, sort: str, cursor: str):
    parsed = _split_cursor(cursor)
    if parsed is None:
        return statement
    value, listing_id = parsed
    if sort == "price":
        if value is None:
            return statement.where(Listing.price.is_(None), Listing.id < listing_id)
        return statement.where(
            or_(
                Listing.price > value,
                and_(Listing.price == value, Listing.id < listing_id),
                Listing.price.is_(None),
            )
        )
    if sort == "ppm2":
        ratio = _ppm2_expression()
        if value is None:
            return statement.where(ratio.is_(None), Listing.id < listing_id)
        return statement.where(
            or_(
                ratio > value,
                and_(ratio == value, Listing.id < listing_id),
                ratio.is_(None),
            )
        )
    return statement


def _apply_mode(statement, mode: str):
    if mode == "novos":
        return statement.where(_unseen())
    if mode in {"yes", "no", "maybe"}:
        return statement.where(Triage.interested == mode)
    return statement


def _paginate(statement, page: int, before_id: int | None = None):
    if before_id is not None:
        # Keyset for the default order: triaging a card no longer shifts the next page.
        return statement.where(Listing.id < before_id).limit(PAGE_SIZE + 1)
    return statement.limit(PAGE_SIZE + 1).offset((page - 1) * PAGE_SIZE)


def _count_rows(session: Session, filters: Filters, mode: str = "novos") -> int:
    """Count individual cards for the list header (the deck counts groups)."""
    statement = (
        select(func.count(Listing.id))
        .select_from(Listing)
        .outerjoin(Triage, Triage.listing_id == Listing.id)
    )
    if mode not in {"yes", "maybe"}:
        statement = statement.where(Listing.is_active.is_(True))
    statement = _apply_mode(statement, mode)
    if mode == "novos":
        statement = statement.where(_deck_scope())
    statement = _apply_filters(statement, filters)
    return session.scalar(statement) or 0


def _count_groups(session: Session, filters: Filters, mode: str = "novos") -> int:
    """Count distinct listing groups for a mode; the deck and the list share this metric."""
    grouped = func.count(func.distinct(effective_group_key()))
    ungrouped = func.count(func.distinct(case((effective_group_key().is_(None), Listing.id))))
    statement = (
        select(grouped + ungrouped)
        .select_from(Listing)
        .outerjoin(Triage, Triage.listing_id == Listing.id)
    )
    if mode not in {"yes", "maybe"}:
        statement = statement.where(Listing.is_active.is_(True))
    statement = _apply_mode(statement, mode)
    if mode == "novos":
        statement = statement.where(_deck_scope())
    statement = _apply_filters(statement, filters)
    return session.scalar(statement) or 0


def fetch_cards(
    session: Session,
    filters: Filters,
    mode: str = "novos",
    page: int = 1,
    sort: str = "recent",
    with_total: bool = True,
    settings: Settings | None = None,
    before_id: int | None = None,
    cursor: str | None = None,
) -> tuple[list[dict], bool, int]:
    """Return (cards, has_next, total) for a triage mode; total counts distinct listings."""
    statement = _apply_mode(
        _card_statement(filters, include_inactive=mode in {"yes", "maybe"}), mode
    )
    total = _count_rows(session, filters, mode) if with_total else 0
    statement = _order(statement, sort)

    if cursor and sort in {"price", "ppm2"}:
        statement = _apply_cursor(statement, sort, cursor)
        rows = session.execute(statement.limit(PAGE_SIZE + 1)).all()
    else:
        rows = session.execute(
            _paginate(statement, page, before_id if sort == "recent" else None)
        ).all()
    has_next = len(rows) > PAGE_SIZE
    rows = rows[:PAGE_SIZE]
    listings = [listing for listing, _triage in rows]
    counts = _sources_counts(session, {_effective_key(listing) for listing in listings})
    insight_map = _insight_map(session, listings, settings)
    median_map = _median_map(session, listings, settings)
    cards = [
        card_payload(
            listing,
            triage,
            counts.get(_effective_key(listing), 1),
            insight=insight_map.get(listing.id),
            median=median_map.get(listing.neighborhood or ""),
        )
        for listing, triage in rows
    ]
    return cards, has_next, total


def _effective_key(listing: Listing) -> str | None:
    return listing.group_key_override or listing.group_key


def _insight_map(session: Session, listings: list[Listing], settings: Settings | None):
    if settings is None or not listings:
        return {}
    drops = price_drops(session, [listing.id for listing in listings])
    return build_insights(listings, settings, drops)


def _median_map(session: Session, listings: list[Listing], settings: Settings | None):
    if settings is None or not listings:
        return {}
    return medians(session, {listing.neighborhood or "" for listing in listings}, settings)


def _unique_cards(
    rows,
    limit: int,
    insight_map: dict | None = None,
    median_map: dict | None = None,
):
    cards: list[dict] = []
    groups: dict[int, str | None] = {}
    seen_groups: set[str] = set()
    insight_map = insight_map or {}
    median_map = median_map or {}
    for listing, triage in rows:
        key = _effective_key(listing) or f"id:{listing.id}"
        if key in seen_groups:
            continue
        seen_groups.add(key)
        cards.append(
            card_payload(
                listing,
                triage,
                1,
                insight=insight_map.get(listing.id),
                median=median_map.get(listing.neighborhood or ""),
            )
        )
        groups[listing.id] = _effective_key(listing)
        if len(cards) >= limit:
            break
    return cards, groups


def fetch_deck(
    session: Session,
    filters: Filters,
    limit: int = DECK_SIZE,
    settings: Settings | None = None,
) -> tuple[list[dict], int]:
    """Return (cards, remaining_groups) with one card per effective group key."""
    statement = (
        _card_statement(filters)
        .where(_unseen(), _deck_scope())
        .order_by(Listing.first_seen_at.desc(), Listing.id.desc())
    )
    # A single group can contribute many rows; fetch in batches until enough distinct groups
    # are available instead of assuming a fixed duplicate ratio.
    rows = []
    offset = 0
    cards, groups = [], {}
    while len(cards) < limit and len(rows) < 1000:
        batch = session.execute(statement.limit(100).offset(offset)).all()
        if not batch:
            break
        rows.extend(batch)
        offset += len(batch)
        cards, groups = _unique_cards(rows, limit)
    listings = [listing for listing, _triage in rows]
    insight_map = _insight_map(session, listings, settings)
    median_map = _median_map(session, listings, settings)
    cards, groups = _unique_cards(rows, limit, insight_map, median_map)
    counts = _sources_counts(session, set(groups.values()))
    for card in cards:
        group_key = groups.get(card["id"])
        card["sources_count"] = counts.get(group_key, 1) if group_key else 1
    return cards, _count_groups(session, filters)


def _source_host(listing: Listing) -> str:
    source = listing.source
    if source is None or not isinstance(source.config, dict):
        return ""
    return str(source.config.get("host") or "")


def _image_urls(listing: Listing) -> tuple[str, str]:
    host = _source_host(listing)
    photos = [fixed for photo in (listing.photos or []) if (fixed := absolute_image_url(host, photo))]
    large = absolute_image_url(host, listing.photo_large) or (photos[0] if photos else None)
    photo = photos[0] if photos else None
    thumb_url = f"/img?u={quote(photo, safe='')}&w=640" if photo else PLACEHOLDER
    large_url = f"/img?u={quote(large, safe='')}&w=1200" if large else PLACEHOLDER
    return thumb_url, large_url


def _price_metrics(listing: Listing) -> tuple[Decimal | None, Decimal | None]:
    price = Decimal(listing.price) if listing.price is not None else None
    area = listing.area_usable or listing.area_land
    ppm2 = (price / Decimal(area)).quantize(Decimal("1")) if price and area else None
    return price, ppm2


def card_payload(
    listing: Listing,
    triage: Triage | None,
    sources_count: int | None,
    insight: CardInsights | None = None,
    median: Decimal | None = None,
) -> dict:
    thumb_url, large_url = _image_urls(listing)
    price, ppm2 = _price_metrics(listing)
    insight = insight or CardInsights()
    notes = (triage.notes or "") if triage else ""

    return {
        "id": listing.id,
        "title": (listing.title or "")[:120],
        "price": price,
        "price_per_sqm": ppm2,
        "median_ppm2": median,
        "ppm2_delta_pct": delta_percent(listing, median),
        "neighborhood": listing.neighborhood or "—",
        "property_type": listing.property_type or "—",
        "area_usable": listing.area_usable,
        "area_land": listing.area_land,
        "bedrooms": listing.bedrooms,
        "bathrooms": listing.bathrooms,
        "parking": listing.parking,
        "source_id": listing.source_id,
        "url": listing.url,
        "photo_url": thumb_url,
        "photo_large_url": large_url,
        "sources_count": sources_count or 1,
        "seen": bool(triage.seen) if triage else False,
        "interested": triage.interested if triage else None,
        "notes": notes,
        "has_notes": bool(notes),
        "notes_preview": notes[:80],
        "is_new": insight.is_new,
        "price_drop": insight.price_drop,
        "is_stale": insight.is_stale,
        "missing": insight.missing,
        "first_seen_at": listing.first_seen_at,
        "is_active": listing.is_active,
    }


def filter_options(session: Session) -> dict:
    """Neighbourhoods and sources for the filter form, cached briefly per database."""
    key = str(session.get_bind().url)
    now = time.monotonic()
    with _options_lock:
        cached = _options_cache.get(key)
        if cached is not None and now - cached[0] < OPTIONS_TTL_SECONDS:
            return cached[1]

    result = _load_filter_options(session)
    with _options_lock:
        _options_cache[key] = (now, result)
    return result


def _load_filter_options(session: Session) -> dict:
    neighborhoods = list(
        session.scalars(
            select(Listing.neighborhood)
            .where(Listing.is_active.is_(True), Listing.neighborhood.is_not(None))
            .group_by(Listing.neighborhood)
            .order_by(func.count(Listing.id).desc())
            .limit(100)
        )
    )
    sources = list(
        session.scalars(
            select(Listing.source_id)
            .where(Listing.is_active.is_(True))
            .group_by(Listing.source_id)
            .order_by(Listing.source_id)
        )
    )
    return {"neighborhoods": neighborhoods, "sources": sources}
