"""Session helpers shared by the web/API modules."""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import Form, HTTPException, Request

from ..app_settings import app_login_required
from ..auth import secret_matches
from ..config import Settings

BASE_DIR = Path(__file__).parent
CSRF_SESSION_KEY = "csrf"
CSRF_HEADER = "X-CSRF-Token"
CSRF_INVALID = "sessão expirada; recarregue a página"
LOGIN_PATH = "/login"
DATABASE_EPOCH_HEADER = "X-Database-Epoch"
RESTORED_DATABASE = "banco de dados restaurado"


def csrf_token(request: Request) -> str:
    """Return the session CSRF token, creating it on first use."""
    token = request.session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        request.session[CSRF_SESSION_KEY] = token
    return token


def verify_csrf(request: Request, token: str | None) -> None:
    """Reject a state-changing request whose token does not match the session."""
    expected = request.session.get(CSRF_SESSION_KEY) or ""
    if not expected or not token or not secret_matches(token, expected):
        raise HTTPException(status_code=400, detail=CSRF_INVALID)


def require_csrf(request: Request, csrf: str | None = Form(default=None)) -> None:
    """Dependency for FastAPI: accept a form field or the ``X-CSRF-Token`` header."""
    ensure_auth(request)
    verify_csrf(request, csrf or request.headers.get(CSRF_HEADER))


def ensure_auth(request: Request) -> None:
    """Reject unauthenticated requests unless app login is disabled by the admin."""
    if request.session.get("authenticated") or not app_login_required(settings_of(request)):
        return
    if request.url.path in {"/export.csv", "/export.json"} and (
        request.headers.get("sec-fetch-mode") == "navigate"
        or "text/html" in request.headers.get("accept", "")
    ):
        # HTMX clients: return 303 with HX-Redirect header
        if request.headers.get("HX-Request"):
            raise HTTPException(
                status_code=303,
                headers={"HX-Redirect": LOGIN_PATH},
            )
        raise HTTPException(status_code=303, headers={"Location": LOGIN_PATH})
    # HTMX clients on other endpoints: return 303 with HX-Redirect
    if request.headers.get("HX-Request"):
        raise HTTPException(
            status_code=303,
            headers={"HX-Redirect": LOGIN_PATH},
        )
    raise HTTPException(status_code=401, detail="não autenticado")


def settings_of(request: Request) -> Settings:
    return request.app.state.settings
