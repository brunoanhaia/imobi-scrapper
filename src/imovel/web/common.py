"""Templates, filters and the session helper shared by every web module."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from .. import __version__
from ..backup import human_size
from ..config import Settings, get_settings

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.auto_reload = False
templates.env.globals["app_version"] = __version__
_DISPLAY_TZ = ZoneInfo(get_settings().tz)


class LoginLimiter:
    """Process-local failed-login throttle: N failures in a window, then a lockout."""

    def __init__(self, attempts: int = 5, window: float = 300.0, lockout: float = 300.0) -> None:
        """Configure the failure budget and the lockout duration."""
        self.attempts = attempts
        self.window = window
        self.lockout = lockout
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def locked_for(self, key: str) -> float:
        """Seconds remaining in the lockout (0 when the key is free)."""
        now = time.monotonic()
        with self._lock:
            until = self._locked_until.get(key)
            if until is None:
                return 0.0
            if until <= now:
                self._locked_until.pop(key, None)
                return 0.0
            return until - now

    def register_failure(self, key: str) -> None:
        """Record a failed attempt and start the lockout once the budget is spent."""
        now = time.monotonic()
        with self._lock:
            failures = [at for at in self._failures.get(key, []) if now - at < self.window]
            failures.append(now)
            if len(failures) >= self.attempts:
                self._locked_until[key] = now + self.lockout
                failures = []
            self._failures[key] = failures

    def reset(self, key: str) -> None:
        """Clear the failures after a successful login."""
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)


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
