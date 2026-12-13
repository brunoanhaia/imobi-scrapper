"""Small helpers for secrets that live in the shared state volume."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

SETUP_TOKEN_FILENAME = "setup_token"  # nosec - filename, not a secret
ADMIN_SECRET_FILENAME = "admin_secret_key"  # nosec - filename, not a secret


def load_or_create_secret(path: Path, nbytes: int = 32) -> str:
    """Return the secret in ``path``, creating a random owner-only file on first use."""
    try:
        value = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        value = ""
    if value:
        return value

    token = secrets.token_urlsafe(nbytes)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # Another worker won the race; use its value.
        return path.read_text(encoding="utf-8").strip()
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(token + "\n")
    return token


def remove_secret(path: Path) -> None:
    """Delete a one-time secret, ignoring a file that never existed."""
    path.unlink(missing_ok=True)
