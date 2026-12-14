"""Templates, filters and the session helper shared by every web module."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Form, HTTPException, Request
from fastapi.templating import Jinja2Templates

from .. import __version__
from ..auth import secret_matches
from ..backup import human_size
from ..config import Settings

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.auto_reload = False
templates.env.globals["app_version"] = __version__


@lru_cache(maxsize=16)
def _display_tz(name: str) -> ZoneInfo:
    """Resolve the configured timezone on first use, not at import time."""
    return ZoneInfo(name)

CSRF_SESSION_KEY = "csrf"
CSRF_HEADER = "X-CSRF-Token"
CSRF_INVALID = "sessão expirada; recarregue a página"


def csrf_token(request: Request) -> str:
    """Return the session CSRF token, creating it on first use."""
    token = request.session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        request.session[CSRF_SESSION_KEY] = token
    return token


templates.env.globals["csrf_token"] = csrf_token


def verify_csrf(request: Request, token: str | None) -> None:
    """Reject a state-changing request whose token does not match the session."""
    expected = request.session.get(CSRF_SESSION_KEY) or ""
    if not expected or not token or not secret_matches(token, expected):
        raise HTTPException(status_code=400, detail=CSRF_INVALID)


def require_csrf(request: Request, csrf: str | None = Form(default=None)) -> None:
    """Dependency for FastAPI: accept a form field or the ``X-CSRF-Token`` header."""
    # Check the session first: an expired POST must redirect to the login flow instead of
    # reporting a CSRF mismatch (the token lives in the session that just expired).
    ensure_auth(request)
    verify_csrf(request, csrf or request.headers.get(CSRF_HEADER))


def _brl(value: object) -> str:
    """Format a number as Brazilian reais, or a dash when empty."""
    if value in (None, ""):
        return "—"
    try:
        number = Decimal(value)  # type: ignore[arg-type]
    except Exception:  # noqa: BLE001 - template filters must never explode
        return str(value)
    return f"{number:,.0f}".replace(",", ".")


def _int_or_dash(value: object) -> str:
    return "—" if value in (None, "") else str(int(value))  # type: ignore[arg-type]


def _http_url(value: object) -> str:
    """Render only absolute http(s) links; never a ``javascript:``/``data:`` target."""
    url = str(value or "")
    return url if url.startswith(("http://", "https://")) else "#"


_TYPE_LABELS = {
    "house": "Casa",
    "apartment": "Apartamento",
    "land": "Terreno",
    "farm": "Chácara",
    "commercial": "Comercial",
}


def _type_label(value: object) -> str:
    """Translate the stored English property type for the pt-BR UI."""
    key = str(value or "").lower()
    return _TYPE_LABELS.get(key, str(value).capitalize() if value else "Imóvel")


def _date(value: object, timezone: str) -> str:
    """Render a stored timestamp as a date in the application timezone."""
    if not isinstance(value, datetime):
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(_display_tz(timezone)).strftime("%d/%m/%Y")


def _datetime(value: object, timezone: str) -> str:
    """Format a stored timestamp in the application timezone."""
    if not isinstance(value, datetime):
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(_display_tz(timezone)).strftime("%d/%m/%Y %H:%M")


templates.env.filters["brl"] = _brl
templates.env.filters["dash"] = _int_or_dash
templates.env.filters["filesize"] = human_size
templates.env.filters["datetime"] = _datetime
templates.env.filters["date"] = _date
templates.env.filters["type_label"] = _type_label
templates.env.filters["http_url"] = _http_url


def ensure_auth(request: Request) -> None:
    """Reject a request whose session has not been authenticated yet.

    A 303 avoids re-posting the original body to ``/login`` (307 used to turn an expired
    session into a 422). HTMX requests get ``HX-Redirect`` so the login page replaces the
    document instead of being injected into the target fragment.
    """
    if request.session.get("authenticated"):
        return
    if request.headers.get("HX-Request"):
        raise HTTPException(status_code=401, headers={"HX-Redirect": "/login"})
    raise HTTPException(status_code=303, headers={"Location": "/login"})


def settings_of(request: Request) -> Settings:
    return request.app.state.settings
