"""Shared constants and small helpers used by several route modules."""

from __future__ import annotations

import hashlib
from urllib.parse import urlencode, urlsplit

from sqlalchemy import select

from ..models import Listing, Triage
from ..querying import _apply_filters, _unseen

DECISIONS = {"yes", "no", "maybe", "seen"}
BULK_DECISIONS = {"yes", "no", "maybe"}
BULK_ACTIONS = {"yes": "Aprovar", "no": "Remover", "maybe": "Marcar como talvez"}
INVALID_DECISION = "decisão inválida"
LISTING_NOT_FOUND = "imóvel não encontrado"
MAX_BULK = 5000
MAX_PAGE = 10000
BULK_TOO_MANY = "muitos imóveis ({limit}+); refine os filtros antes de aplicar em lote"


def safe_next(value: str) -> str:
    """Only allow plain relative in-app paths (no open redirect, no header tricks)."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return ""
    if "\\" in value or any(ord(char) < 0x20 for char in value):
        return ""
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return ""
    return value


def with_params(url: str, **params: object) -> str:
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode({k: str(v) for k, v in params.items()})}"


def bulk_statement(filters):
    """Active, unseen listings matching the current filters."""
    return _apply_filters(
        select(Listing)
        .outerjoin(Triage, Triage.listing_id == Listing.id)
        .where(Listing.is_active.is_(True), _unseen()),
        filters,
    )


def bulk_token(listings: list[Listing]) -> str:
    """Stable fingerprint of the previewed ids, so apply refuses a changed set."""
    return hashlib.sha256(",".join(str(listing.id) for listing in listings).encode()).hexdigest()[:16]


def next_list_url(path: str, cards: list[dict], query: str, sort: str, page: int) -> str:
    """Build the sentinel URL for the next page, using a stable cursor per sort."""
    if sort == "recent" and cards:
        parts = (query, f"sort={sort}", f"before={cards[-1]['id']}")
    elif sort in {"price", "ppm2"} and cards:
        value = cards[-1].get("price" if sort == "price" else "price_per_sqm")
        token = "null" if value is None else str(value)
        parts = (query, f"sort={sort}", f"cursor={token}:{cards[-1]['id']}")
    else:
        parts = (query, f"sort={sort}", f"page={page + 1}")
    return f"{path}?{'&'.join(part for part in parts if part)}"
