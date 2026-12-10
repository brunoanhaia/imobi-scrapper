"""Templates, filters and the session helper shared by every web module."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from ..backup import human_size
from ..config import Settings, get_settings

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.auto_reload = False
_DISPLAY_TZ = ZoneInfo(get_settings().tz)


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


def _datetime(value: object) -> str:
    """Format a stored timestamp in the application timezone."""
    if not isinstance(value, datetime):
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(_DISPLAY_TZ).strftime("%d/%m/%Y %H:%M")


templates.env.filters["brl"] = _brl
templates.env.filters["dash"] = _int_or_dash
templates.env.filters["filesize"] = human_size
templates.env.filters["datetime"] = _datetime


def ensure_auth(request: Request) -> None:
    """Reject a request whose session has not been authenticated yet."""
    if not request.session.get("authenticated"):
        # Not an endpoint: this helper is used by several routes, so the 307 has no
        # decorator to document it on.
        raise HTTPException(status_code=307, headers={"Location": "/login"})  # NOSONAR


def settings_of(request: Request) -> Settings:
    return request.app.state.settings
