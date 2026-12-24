"""Filters shared by the web UI and the exporters (no web imports, so no cycle)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, quote

from sqlalchemy import Float, and_, case, false, func, or_, select
from sqlalchemy.orm import aliased

from .limits import COUNT_MAX
from .models import Listing, PriceHistory, Triage, utcnow

MAX_FILTER_DECIMAL = Decimal("10000000000")


def _area_expression():
    """First non-zero area column, matching the Python ``or`` fallback chain."""
    return func.coalesce(
        func.nullif(Listing.area_usable, 0),
        func.nullif(Listing.area_land, 0),
        func.nullif(Listing.area_total, 0),
    )


def _usable_total_area_expression():
    """Useful area for the minimum filter: usable, then total (land excluded)."""
    return func.coalesce(
        func.nullif(Listing.area_usable, 0),
        func.nullif(Listing.area_total, 0),
    )


def _ppm2_expression():
    """Price per m², or SQL NULL when price or area is not positive."""
    area = func.cast(_area_expression(), Float)
    valid = and_(Listing.price > 0, area > 0)
    return case((valid, func.cast(Listing.price, Float) / area), else_=None)


def _is_grouping(groups: list[str]) -> bool:
    if len(groups) > 2:
        return True
    return (
        len(groups) == 2
        and len(groups[1]) == 3
        and len(groups[0]) <= 3
        and groups[0] != "0"
    )


def _normalize_amount(raw: str) -> str:
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            return raw.replace(".", "").replace(",", ".")
        return raw.replace(",", "")
    if "," in raw:
        groups = raw.split(",")
        return "".join(groups) if _is_grouping(groups) else raw.replace(",", ".")
    if "." in raw:
        groups = raw.split(".")
        return "".join(groups) if _is_grouping(groups) else raw
    return raw


def _decimal(value: str | None) -> Decimal | None:
    """Parse pt-BR and ISO amounts without turning ``250000.50`` into ``25000050``."""
    if not value:
        return None
    raw = value.strip().replace("\u00a0", "")
    if not raw:
        return None
    raw = _normalize_amount(raw)
    try:
        number = Decimal(raw)
    except (InvalidOperation, ValueError, OverflowError):
        return None
    if not number.is_finite():
        return None
    # Keep the value inside the Numeric(12, 2) domain: hostile/huge filters must not reach
    # the database driver (Postgres rejects them and SQLite can overflow).
    return max(-MAX_FILTER_DECIMAL, min(number, MAX_FILTER_DECIMAL))

def _decimal_text(value: Decimal) -> str:
    """Serialize a Decimal for JSON/forms, keeping a three-digit fraction distinct."""
    raw = str(value)
    if len(raw.partition(".")[2]) == 3 and "E" not in raw:
        raw += "0"
    return raw


def _canonical(value: Decimal) -> str:
    """URL-encode ``_decimal_text`` for query strings."""
    return quote(_decimal_text(value))


def _bedrooms(value: str | None) -> int | None:
    if not value:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    # One bounded value represents every minimum that no valid listing can meet.
    return min(number, COUNT_MAX + 1) if number >= 0 else None


@dataclass
class Filters:
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    neighborhoods: list[str] = field(default_factory=list)
    bedrooms: int | None = None
    parking: int | None = None
    area_min: Decimal | None = None
    land_min: Decimal | None = None
    max_ppm2: Decimal | None = None
    property_type: str | None = None
    source_id: str | None = None
    q: str | None = None
    new_only: bool = False
    has_drop: bool = False
    complete_only: bool = False

    @classmethod
    def from_params(cls, params) -> Filters:
        neighborhoods = [value for value in params.getlist("bairro") if value]
        return cls(
            min_price=_decimal(params.get("preco_min")),
            max_price=_decimal(params.get("preco_max")),
            neighborhoods=neighborhoods,
            bedrooms=_bedrooms(params.get("quartos")),
            parking=_bedrooms(params.get("vagas")),
            area_min=_decimal(params.get("area_min")),
            land_min=_decimal(params.get("terreno_min")),
            max_ppm2=_decimal(params.get("ppm2_max")),
            property_type=params.get("tipo") or None,
            source_id=params.get("fonte") or None,
            q=(params.get("q") or "").strip() or None,
            new_only=params.get("novo") == "1",
            has_drop=params.get("desconto") == "1",
            complete_only=params.get("completo") == "1",
        )

    @classmethod
    def from_query_string(cls, query_string: str | None) -> Filters:
        """Rebuild filters from the hidden field the deck posts back."""
        if not query_string:
            return cls()
        return cls.from_params(QueryString(parse_qs(query_string, keep_blank_values=True)))

    def as_query(self) -> str:
        parts: list[str] = []
        if self.min_price is not None:
            parts.append(f"preco_min={_canonical(self.min_price)}")
        if self.max_price is not None:
            parts.append(f"preco_max={_canonical(self.max_price)}")
        if self.bedrooms:
            parts.append(f"quartos={self.bedrooms}")
        if self.parking:
            parts.append(f"vagas={self.parking}")
        if self.area_min is not None:
            parts.append(f"area_min={_canonical(self.area_min)}")
        if self.land_min is not None:
            parts.append(f"terreno_min={_canonical(self.land_min)}")
        if self.max_ppm2 is not None:
            parts.append(f"ppm2_max={_canonical(self.max_ppm2)}")
        if self.property_type:
            parts.append(f"tipo={quote(self.property_type)}")
        if self.source_id:
            parts.append(f"fonte={quote(self.source_id)}")
        for neighborhood in self.neighborhoods:
            parts.append(f"bairro={quote(neighborhood)}")
        if self.q:
            parts.append(f"q={quote(self.q)}")
        if self.new_only:
            parts.append("novo=1")
        if self.has_drop:
            parts.append("desconto=1")
        if self.complete_only:
            parts.append("completo=1")
        return "&".join(parts)

    @property
    def is_empty(self) -> bool:
        # Decimal("0") is a real bound; the old truthiness test hid a "preço mín. 0" filter.
        return not (
            self.min_price is not None
            or self.max_price is not None
            or self.neighborhoods
            or self.bedrooms
            or self.parking
            or self.area_min is not None
            or self.land_min is not None
            or self.max_ppm2 is not None
            or self.property_type
            or self.source_id
            or self.q
            or self.new_only
            or self.has_drop
            or self.complete_only
        )


class QueryString:
    """Minimal mapping with ``get``/``getlist`` over a parsed query string."""

    def __init__(self, values: dict[str, list[str]]) -> None:
        """Wrap the parsed query string values."""
        self._values = values

    def get(self, key: str) -> str | None:
        values = self._values.get(key)
        return values[0] if values else None

    def getlist(self, key: str) -> list[str]:
        return list(self._values.get(key, []))


def _unseen() -> object:
    return or_(Triage.listing_id.is_(None), Triage.seen.is_(False))


def effective_group_key(column=Listing):
    """SQL expression for the group key after manual merge/split overrides."""
    return func.coalesce(column.group_key_override, column.group_key)


def _deck_scope():
    """Deck rules: unseen listing whose whole group was not already triaged."""
    # Deciding on one flat must remove its duplicates from the deck, or the same property comes
    # back from another portal a few swipes later.
    triaged = aliased(Listing)
    triaged_group_key = func.coalesce(triaged.group_key_override, triaged.group_key)
    triaged_groups = (
        select(triaged_group_key)
        .join(Triage, Triage.listing_id == triaged.id)
        .where(Triage.seen.is_(True), triaged_group_key.is_not(None))
    )
    current_group_key = effective_group_key()
    return or_(current_group_key.is_(None), current_group_key.notin_(triaged_groups))


def _apply_numeric_filters(statement, filters: Filters):
    if filters.min_price is not None:
        statement = statement.where(Listing.price >= filters.min_price)
    if filters.max_price is not None:
        statement = statement.where(Listing.price <= filters.max_price)
    if filters.bedrooms:
        condition = (
            Listing.bedrooms >= filters.bedrooms if filters.bedrooms <= COUNT_MAX else false()
        )
        statement = statement.where(condition)
    if filters.area_min is not None:
        statement = statement.where(
            _usable_total_area_expression() >= filters.area_min
        )
    if filters.land_min is not None:
        statement = statement.where(Listing.area_land >= filters.land_min)
    if filters.parking:
        statement = statement.where(Listing.parking >= filters.parking)
    if filters.max_ppm2 is not None:
        statement = statement.where(_ppm2_expression() <= filters.max_ppm2)
    return statement


def _apply_text_filters(statement, filters: Filters):
    if filters.neighborhoods:
        statement = statement.where(Listing.neighborhood.in_(filters.neighborhoods))
    if filters.property_type:
        statement = statement.where(Listing.property_type == filters.property_type)
    if filters.source_id:
        statement = statement.where(Listing.source_id == filters.source_id)
    if filters.q:
        needle = f"%{filters.q}%"
        statement = statement.where(
            or_(
                Listing.title.ilike(needle),
                Listing.address.ilike(needle),
                Listing.neighborhood.ilike(needle),
                Listing.description.ilike(needle),
            )
        )
    return statement


def _apply_status_filters(statement, filters: Filters):
    if filters.new_only:
        statement = statement.where(Listing.first_seen_at >= utcnow() - timedelta(hours=48))
    if filters.complete_only:
        statement = statement.where(
            Listing.price.is_not(None),
            _area_expression().is_not(None),
            Listing.photo_large.is_not(None),
            Listing.bedrooms.is_not(None),
        )
    if filters.has_drop:
        latest = (
            select(PriceHistory.price)
            .where(PriceHistory.listing_id == Listing.id)
            .order_by(PriceHistory.seen_at.desc(), PriceHistory.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        previous = (
            select(PriceHistory.price)
            .where(PriceHistory.listing_id == Listing.id)
            .order_by(PriceHistory.seen_at.desc(), PriceHistory.id.desc())
            .offset(1)
            .limit(1)
            .scalar_subquery()
        )
        statement = statement.where(latest < previous)
    return statement


def _apply_filters(statement, filters: Filters):
    statement = _apply_numeric_filters(statement, filters)
    statement = _apply_text_filters(statement, filters)
    return _apply_status_filters(statement, filters)


