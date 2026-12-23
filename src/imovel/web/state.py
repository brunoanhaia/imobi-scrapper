"""Shared constants and small helpers used by several route modules."""

from __future__ import annotations

import hashlib
from urllib.parse import quote, urlencode, urlsplit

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
    if not value:
        return ""
    if not value.startswith("/") or value.startswith("//"):
        return ""
    if "\\" in value or any(ord(char) < 0x20 for char in value):
        return ""
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return ""
    # Additional safety: reject paths that look like they contain a netloc
    # (e.g., "/evil.com" or "/sub.example.com/path")
    path_segments = [seg for seg in parts.path.split("/") if seg]
    if path_segments and "." in path_segments[0] and not path_segments[0].startswith("."):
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
    ids = sorted(listing.id for listing in listings)
    return hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest()[:16]


def next_list_url(path: str, cards: list[dict], query: str, sort: str, page: int) -> str:
    """Build the sentinel URL for the next page, using a stable cursor per sort."""
    if cards and sort in {"recent", "price", "ppm2"}:
        last = cards[-1]
        if sort == "recent":
            value = last["first_seen_at"].isoformat()
        else:
            value = last["price" if sort == "price" else "sort_ppm2"]
        token = "null" if value is None else quote(str(value), safe=":")
        parts = (query, f"sort={sort}", f"cursor={token}:{last['id']}")
    else:
        parts = (query, f"sort={sort}", f"page={page + 1}")
    return f"{path}?{'&'.join(part for part in parts if part)}"
