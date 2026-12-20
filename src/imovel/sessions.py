"""Server-side session epoch: revoke stateless signed cookies without a session table."""

from __future__ import annotations

import os
import secrets
import threading
import time
from pathlib import Path

EPOCH_FILENAME = "session_epoch"
DATABASE_EPOCH_FILENAME = "database_epoch"


def _session_timestamps(session) -> tuple[float, float] | None:
    """Return ``(issued_at, last_seen)`` when both are usable positive numbers."""
    try:
        issued_at = float(session.get("issued_at", 0) or 0)
        last_seen = float(session.get("last_seen", 0) or 0)
    except (TypeError, ValueError):
        return None
    if issued_at <= 0 or last_seen <= 0:
        return None
    return issued_at, last_seen


def session_active(
    session,
    current_epoch: str,
    idle_seconds: float,
    max_age_seconds: float,
    now: float | None = None,
) -> bool:
    """Return whether a signed session is authenticated, current and within both lifetimes.

    The web middleware and the sqladmin backend share this check so a stale cookie cannot be
    accepted by one path after the other rejects it. ``issued_at`` bounds the absolute
    lifetime even when activity keeps refreshing ``last_seen``.
    """
    if not session.get("authenticated"):
        return False
    if session.get("epoch") != current_epoch:
        return False
    stamps = _session_timestamps(session)
    if stamps is None:
        return False
    issued_at, last_seen = stamps
    moment = time.time() if now is None else now
    if moment - issued_at > max_age_seconds:
        return False
    if moment - last_seen > idle_seconds:
        return False
    return True


class SessionEpoch:
    """A random token stored in the shared state volume and copied into each session.

    Rotating the token invalidates every signed session cookie (logout, incident response).
    The file is shared by all workers and survives a restart; losing it only forces a login.
    """

    def __init__(self, path: Path) -> None:
        """Create the epoch file on first use with owner-only permissions."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._ensure()

    def _read(self) -> str:
        try:
            return self.path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _ensure(self) -> None:
        try:
            handle = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(secrets.token_urlsafe(32))

    def current(self) -> str:
        """Return the active epoch, creating it if another process removed the file."""
        token = self._read()
        if token:
            return token
        self._ensure()
        return self._read()

    def rotate(self) -> str:
        """Replace the epoch atomically, invalidating every existing session."""
        token = secrets.token_urlsafe(32)
        temporary = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        with self._lock:
            temporary.write_text(token, encoding="utf-8")
            temporary.chmod(0o600)
            os.replace(temporary, self.path)
        return token
