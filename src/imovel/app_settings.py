"""Application-level preferences editable by the administrator in the back office."""

from __future__ import annotations

from .config import Settings
from .db import session_scope
from .models import AppSetting

DEFAULT_REQUIRE_LOGIN = True


def ensure_app_settings(settings: Settings) -> None:
    """Create the singleton preferences row with the secure default when missing."""
    with session_scope(settings) as session:
        if session.get(AppSetting, 1) is None:
            session.add(AppSetting(id=1, require_login=DEFAULT_REQUIRE_LOGIN))


def app_login_required(settings: Settings) -> bool:
    """Return whether the triage app requires an authenticated admin session."""
    with session_scope(settings) as session:
        row = session.get(AppSetting, 1)
        return DEFAULT_REQUIRE_LOGIN if row is None else bool(row.require_login)
