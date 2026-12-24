"""Full export of listings to CSV/JSON, honouring the same filters as the UI."""
# Every column of ``listing`` is exported plus the user triage (seen/interested/notes) and a
# few derived values that make the file useful on its own: price per square metre, how many
# sources advertise the same property, first price and previous price.

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Listing, ListingDetail, PriceHistory, Triage
from .querying import Filters, _apply_filters, _unseen, effective_group_key

SCOPES = {"todos", "novos", "yes", "no", "maybe"}
EXPORT_CHUNK = 500

#: Column order of the CSV. Keep URL early: it is the field people actually open.
FIELDS: tuple[str, ...] = (
    "id",
    "url",
    "title",
    "source_id",
    "external_id",
    "property_type",
    "purpose",
    "city",
    "neighborhood",
    "address",
    "price",
    "condo_fee",
    "iptu",
    "price_per_sqm",
    "price_first",
    "price_previous",
    "area_usable",
    "area_land",
    "area_total",
    "bedrooms",
    "bathrooms",
    "parking",
    "advertiser",
    "photos",
    "photo_large",
    "sources_count",
    "group_key",
    "is_active",
    "seen",
    "interested",
    "notes",
    "classified_at",
    "first_seen_at",
    "last_seen_at",
    "link_checked_at",
    "description",
)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat(timespec="seconds")


def _scope_statement(filters: Filters, scope: str = "todos"):
    statement = (
        select(Listing, Triage)
        .outerjoin(Triage, Triage.listing_id == Listing.id)
        .where(Listing.is_active.is_(True))
        .order_by(Listing.id)
    )
    statement = _apply_filters(statement, filters)
    if scope == "novos":
        statement = statement.where(_unseen())
    elif scope in {"yes", "no", "maybe"}:
        statement = statement.where(Triage.interested == scope)
    return statement


def _source_counts(session: Session, group_keys: set[str | None]) -> dict[str, int]:
    keys = {key for key in group_keys if key}
    if not keys:
        return {}
    rows = session.execute(
        select(effective_group_key(), func.count(func.distinct(Listing.source_id)))
        .where(effective_group_key().in_(keys), Listing.is_active.is_(True))
        .group_by(effective_group_key())
    ).all()
    return dict(rows)


def _details(session: Session, listing_ids: list[int]) -> dict[int, ListingDetail]:
    if not listing_ids:
        return {}
    return {
        row.listing_id: row
        for row in session.scalars(
            select(ListingDetail).where(ListingDetail.listing_id.in_(listing_ids))
        )
    }


def _history(session: Session, listing_ids: list[int]) -> dict[int, list[Decimal]]:
    history: dict[int, list[Decimal]] = {}
    if not listing_ids:
        return history
    for listing_id, price in session.execute(
        select(PriceHistory.listing_id, PriceHistory.price)
        .where(PriceHistory.listing_id.in_(listing_ids))
        .order_by(PriceHistory.listing_id, PriceHistory.seen_at, PriceHistory.id)
    ).all():
        if price is not None:
            history.setdefault(listing_id, []).append(price)
    return history


def rows_for_listings(session: Session, listings: list[Listing]) -> list[dict[str, Any]]:
    """Enrich an already-loaded listing list with the same columns as the streamed export."""
    ids = [listing.id for listing in listings]
    details = _details(session, ids)
    history = _history(session, ids)
    counts = _source_counts(
        session, {listing.group_key_override or listing.group_key for listing in listings}
    )
    return [
        listing_row(
            listing,
            getattr(listing, "triage", None),
            counts.get(listing.group_key_override or listing.group_key, 1),
            history.get(listing.id, []),
            details.get(listing.id),
        )
        for listing in listings
    ]


def iter_rows(
    session: Session, filters: Filters, scope: str = "todos", chunk_size: int = EXPORT_CHUNK
) -> Iterator[dict[str, Any]]:
    """Yield export rows in id-ordered chunks: bounded memory and SQL parameters."""
    last_id = 0
    while True:
        chunk = session.execute(
            _scope_statement(filters, scope).where(Listing.id > last_id).limit(chunk_size)
        ).all()
        if not chunk:
            return
        ids = [listing.id for listing, _triage in chunk]
        counts = _source_counts(
            session,
            {listing.group_key_override or listing.group_key for listing, _ in chunk},
        )
        history = _history(session, ids)
        details = _details(session, ids)
        for listing, triage in chunk:
            key = listing.group_key_override or listing.group_key
            yield listing_row(
                listing,
                triage,
                counts.get(key, 1),
                history.get(listing.id, []),
                details.get(listing.id),
            )
        last_id = ids[-1]


def _rows(session: Session, filters: Filters, scope: str = "todos") -> list[dict[str, Any]]:
    return list(iter_rows(session, filters, scope))


def _detail_field(listing: Listing, detail: ListingDetail | None, field: str):
    """Prefer a listing column, falling back to the enriched detail row when empty."""
    value = getattr(listing, field)
    if value is not None:
        return value
    return getattr(detail, field) if detail is not None else None


def _merged_detail_fields(listing: Listing, detail: ListingDetail | None) -> dict[str, Any]:
    """Merge description, photos and financial/land fields from ListingDetail."""
    description = (detail.description if detail and detail.description else None) or listing.description
    photos = list(listing.photos or []) or list(detail.photos or [] if detail else [])
    return {
        "description": description,
        "photos": photos,
        "condo_fee": _detail_field(listing, detail, "condo_fee"),
        "iptu": _detail_field(listing, detail, "iptu"),
        "area_land": _detail_field(listing, detail, "area_land"),
    }


def listing_row(
    listing: Listing,
    triage: Triage | None,
    sources_count: int | None = None,
    prices: list[Decimal] | None = None,
    detail: ListingDetail | None = None,
) -> dict[str, Any]:
    """One export row: every listing column, the triage flags and derived values."""
    prices = prices or []
    area = listing.area_usable or listing.area_land or listing.area_total
    price = Decimal(listing.price) if listing.price is not None else None
    merged = _merged_detail_fields(listing, detail)
    description = merged["description"]
    photos = merged["photos"]
    condo_fee = merged["condo_fee"]
    iptu = merged["iptu"]
    area_land = merged["area_land"]
    row = {
                "id": listing.id,
                "url": listing.url,
                "title": listing.title,
                "source_id": listing.source_id,
                "external_id": listing.external_id,
                "property_type": listing.property_type,
                "purpose": listing.purpose,
                "city": listing.city,
                "neighborhood": listing.neighborhood,
                "address": listing.address,
                "price": price,
                "condo_fee": condo_fee,
                "iptu": iptu,
                "price_per_sqm": _price_per_sqm(price, area),
                "area_usable": listing.area_usable,
                "area_land": area_land,
                "area_total": listing.area_total,
                "bedrooms": listing.bedrooms,
                "bathrooms": listing.bathrooms,
                "parking": listing.parking,
                "advertiser": listing.advertiser,
                "photos": photos,
                "photo_large": listing.photo_large,
                "sources_count": sources_count or 1,
                "group_key": listing.group_key_override or listing.group_key,
                "is_active": listing.is_active,
                "first_seen_at": _iso(listing.first_seen_at),
                "last_seen_at": _iso(listing.last_seen_at),
                "link_checked_at": _iso(listing.link_checked_at),
                "description": description,
            }
    row.update(_triage_values(triage))
    row["price_first"] = prices[0] if prices else price
    row["price_previous"] = prices[-2] if len(prices) > 1 else None
    return row


def _price_per_sqm(price: Decimal | None, area: Decimal | None) -> Decimal | None:
    if price and area:
        return (price / Decimal(area)).quantize(Decimal("0.01"))
    return None


def _triage_values(triage: Triage | None) -> dict[str, Any]:
    if triage is None:
        return {
            "seen": False,
            "interested": None,
            "notes": None,
            "classified_at": None,
        }
    return {
        "seen": bool(triage.seen),
        "interested": triage.interested,
        "notes": triage.notes,
        "classified_at": _iso(triage.classified_at),
    }


# Spreadsheet programs interpret these as the start of a formula; scraped titles and
# descriptions are untrusted, so a leading apostrophe keeps the cell as text.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        # pt-BR Excel: comma decimals and ';' as separator
        return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    if isinstance(value, bool):
        return "sim" if value else "nao"
    if isinstance(value, list):
        value = "|".join(value)
    text = str(value)
    if isinstance(value, str) and text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def csv_from_rows(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(FIELDS)
    for row in rows:
        writer.writerow([_csv_cell(row.get(field)) for field in FIELDS])
    return buffer.getvalue()


def json_from_rows(rows: list[dict[str, Any]]) -> str:
    payload = [
        {key: (float(value) if isinstance(value, Decimal) else value) for key, value in row.items()}
        for row in rows
    ]
    return json.dumps(payload, ensure_ascii=False, indent=2)


def iter_csv(
    session: Session, filters: Filters, scope: str = "todos"
) -> Iterator[str]:
    """Stream the CSV body in chunks (the caller prepends the BOM)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(FIELDS)
    yield buffer.getvalue()
    buffer.seek(0)
    buffer.truncate(0)
    for row in iter_rows(session, filters, scope):
        writer.writerow([_csv_cell(row.get(field)) for field in FIELDS])
        if buffer.tell() >= 64 * 1024:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
    if buffer.tell():
        yield buffer.getvalue()


def iter_json(
    session: Session, filters: Filters, scope: str = "todos"
) -> Iterator[str]:
    """Stream a JSON array without materialising every row."""
    yield "["
    first = True
    for row in iter_rows(session, filters, scope):
        payload = {
            key: (float(value) if isinstance(value, Decimal) else value)
            for key, value in row.items()
        }
        yield ("" if first else ",\n") + json.dumps(payload, ensure_ascii=False, indent=2)
        first = False
    yield "]\n"


def to_csv(session: Session, filters: Filters, scope: str = "todos") -> str:
    return "".join(iter_csv(session, filters, scope))


def to_json(session: Session, filters: Filters, scope: str = "todos") -> str:
    return "".join(iter_json(session, filters, scope))
