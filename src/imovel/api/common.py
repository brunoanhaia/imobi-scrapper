"""Small dependencies and payload builders shared by the API routers."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, Request

from .. import __version__
from ..config import Settings
from ..models import Listing, ListingDetail, Triage
from ..passwords import MIN_PASSWORD_LENGTH
from ..web.common import CSRF_HEADER, csrf_token, verify_csrf


def ensure_auth(request: Request) -> None:
    """Return a JSON 401 for unauthenticated API callers instead of an HTML redirect."""
    if not request.session.get("authenticated"):
        raise HTTPException(status_code=401, detail="não autenticado")


def require_csrf(request: Request) -> None:
    """Require an authenticated session and a matching ``X-CSRF-Token`` header."""
    ensure_auth(request)
    verify_csrf(request, request.headers.get(CSRF_HEADER))


def settings_of(request: Request) -> Settings:
    """Return the application settings for this request."""
    return request.app.state.settings


def session_payload(request: Request) -> dict:
    """Bootstrap data the React shell needs before rendering any route."""
    configured = request.app.state.setup_state.configured()
    authenticated = request.session.get("authenticated") is True
    return {
        "authenticated": authenticated,
        "configured": configured,
        "csrf": csrf_token(request),
        "version": __version__,
        "backup_enabled": settings_of(request).backup_enabled,
        "tz": settings_of(request).tz,
        "min_password": MIN_PASSWORD_LENGTH,
        "database_epoch": request.app.state.database_epoch.current(),
    }


def _timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.utcoffset() is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _money(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def safe_http_url(value: object) -> str:
    """Expose only absolute http(s) links; never a ``javascript:``/``data:`` target."""
    url = str(value or "")
    return url if url.startswith(("http://", "https://")) else ""


def listing_payload(listing: Listing) -> dict:
    """Full listing payload used by the React detail page."""
    price = listing.price
    area = listing.area_usable or listing.area_land or listing.area_total
    ppm2 = (price / area).quantize(Decimal("1")) if price and area else None
    return {
        "id": listing.id,
        "source_id": listing.source_id,
        "external_id": listing.external_id,
        "url": safe_http_url(listing.url),
        "title": listing.title,
        "description": listing.description,
        "purpose": listing.purpose,
        "property_type": listing.property_type,
        "city": listing.city,
        "neighborhood": listing.neighborhood,
        "address": listing.address,
        "price": _money(listing.price),
        "condo_fee": _money(listing.condo_fee),
        "iptu": _money(listing.iptu),
        "area_usable": _money(listing.area_usable),
        "area_land": _money(listing.area_land),
        "area_total": _money(listing.area_total),
        "price_per_sqm": _money(ppm2),
        "bedrooms": listing.bedrooms,
        "bathrooms": listing.bathrooms,
        "parking": listing.parking,
        "advertiser": listing.advertiser,
        "photos": listing.photos or [],
        "photo_large": listing.photo_large,
        "group_key": listing.group_key_override or listing.group_key,
        "group_key_override": listing.group_key_override,
        "group_key_override_reason": listing.group_key_override_reason,
        "is_active": listing.is_active,
        "deactivated_reason": listing.deactivated_reason,
        "first_seen_at": _timestamp(listing.first_seen_at),
        "last_seen_at": _timestamp(listing.last_seen_at),
    }


def triage_payload(triage: Triage | None) -> dict:
    """Serialize the listing decision and notes."""
    return {
        "seen": bool(triage.seen) if triage else False,
        "interested": triage.interested if triage else None,
        "notes": triage.notes if triage else None,
        "classified_at": _timestamp(triage.classified_at) if triage else None,
    }


def detail_payload(detail: ListingDetail | None) -> dict | None:
    """Serialize the cached listing detail when available."""
    if detail is None:
        return None
    return {
        "title": detail.title,
        "description": detail.description,
        "photos": detail.photos or [],
        "condo_fee": _money(detail.condo_fee),
        "iptu": _money(detail.iptu),
        "area_land": _money(detail.area_land),
        "error": detail.error,
        "fetched_at": _timestamp(detail.fetched_at),
    }