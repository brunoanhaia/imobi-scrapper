"""The single administrator account and the first-run setup state."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .auth import secret_matches
from .config import Settings
from .db import session_scope
from .models import AdminAccount
from .passwords import hash_password, verify_password

CONFIGURED_MARKER = "admin_configured"


def _first(session) -> AdminAccount | None:
    """Return the only administrator row, if it exists."""
    return session.scalars(select(AdminAccount).order_by(AdminAccount.id).limit(1)).first()


def admin_configured(settings: Settings) -> bool:
    """Return whether the administrator account was already created."""
    with session_scope(settings) as session:
        return _first(session) is not None


def create_admin(settings: Settings, username: str, password: str) -> bool:
    """Create the administrator when the table is empty; return whether it was written."""
    try:
        with session_scope(settings) as session:
            if _first(session) is not None:
                return False
            session.add(AdminAccount(username=username, password_hash=hash_password(password)))
    except IntegrityError:
        # Two setup requests raced; the unique username makes exactly one win.
        return False
    return True


def update_admin_credentials(settings: Settings, username: str, password: str) -> None:
    """Create or replace the administrator credentials (CLI recovery path)."""
    with session_scope(settings) as session:
        row = _first(session)
        if row is None:
            session.add(AdminAccount(username=username, password_hash=hash_password(password)))
        else:
            row.username = username or row.username
            row.password_hash = hash_password(password)


def verify_admin(settings: Settings, username: str, password: str) -> bool:
    """Validate a username/password pair against the stored hash."""
    with session_scope(settings) as session:
        row = _first(session)
        if row is None or not secret_matches(username, row.username):
            return False
        return verify_password(password, row.password_hash)


def verify_admin_password(settings: Settings, password: str) -> bool:
    """Validate a password only, used by the restore confirmation."""
    with session_scope(settings) as session:
        row = _first(session)
        return row is not None and verify_password(password, row.password_hash)


class SetupState:
    """Cache whether setup is complete, with a marker shared by the workers."""

    def __init__(self, configured: bool, marker: Path) -> None:
        """Store the initial state and the marker path."""
        self._configured = configured
        self._marker = marker

    def configured(self) -> bool:
        """Return whether the administrator exists, refreshing once from the marker."""
        if not self._configured and self._marker.exists():
            self._configured = True
        return self._configured

    def mark_configured(self) -> None:
        """Remember that setup is complete and persist the shared marker."""
        self._configured = True
        try:
            self._marker.parent.mkdir(parents=True, exist_ok=True)
            self._marker.write_text("1\n", encoding="utf-8")
            self._marker.chmod(0o600)
        except OSError:
            # The in-memory flag is enough for this worker; another worker will read the DB.
            pass


def mark_setup_complete(settings: Settings) -> None:
    """Persist the shared marker after the CLI creates/resets the account."""
    SetupState(True, Path(settings.state_dir) / CONFIGURED_MARKER).mark_configured()


def initialize_setup(
    settings: Settings,
    bootstrap_admin: tuple[str, str] | None = None,
) -> SetupState:
    """Seed an explicit test/bootstrap admin, then return the shared setup state."""
    if bootstrap_admin is not None:
        create_admin(settings, *bootstrap_admin)
    configured = admin_configured(settings)
    marker = Path(settings.state_dir) / CONFIGURED_MARKER
    if configured:
        state = SetupState(True, marker)
        state.mark_configured()
        return state
    # The database is the source of truth: a marker left by an older install must not hide
    # the setup screen after a restore that no longer contains the admin row.
    marker.unlink(missing_ok=True)
    return SetupState(False, marker)
