"""Login, logout and the first authentication surface."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ..admin_account import verify_admin
from ..auth import LoginLimiter, login_keys
from .common import require_csrf, settings_of, templates

router = APIRouter()

HOME_PATH = "/novos"
LOGIN_PATH = "/login"
LOGIN_TEMPLATE = "login.html"


@router.get(LOGIN_PATH, response_class=HTMLResponse)
def login_page(request: Request) -> Response:
    """Show the login form, or go home when the session is already authenticated."""
    if request.session.get("authenticated"):
        return RedirectResponse(HOME_PATH, status_code=303)
    return templates.TemplateResponse(request, LOGIN_TEMPLATE, {"error": None})


@router.post(LOGIN_PATH, response_class=HTMLResponse)
def login(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
) -> Response:
    """Validate the administrator credentials with a shared IP/user throttle."""
    settings = settings_of(request)
    limiter: LoginLimiter = request.app.state.login_limiter
    keys = login_keys(request.client.host if request.client else None, username)
    wait = max(limiter.locked_for(key) for key in keys)
    if wait > 0:
        return templates.TemplateResponse(
            request,
            LOGIN_TEMPLATE,
            {"error": f"Muitas tentativas. Tente novamente em {int(wait) + 1}s."},
            status_code=429,
        )
    if verify_admin(settings, username, password):
        for key in keys:
            limiter.reset(key)
        request.session.clear()
        now = time.time()
        request.session["authenticated"] = True
        request.session["epoch"] = request.app.state.session_epoch.current()
        request.session["issued_at"] = now
        request.session["last_seen"] = now
        return RedirectResponse(HOME_PATH, status_code=303)
    for key in keys:
        limiter.register_failure(key)
    return templates.TemplateResponse(
        request, LOGIN_TEMPLATE, {"error": "Usuário ou senha inválidos"}, status_code=401
    )


@router.post("/logout")
def logout(
    request: Request,
    _csrf: Annotated[None, Depends(require_csrf)],
) -> Response:
    """Rotate the shared session epoch and clear the cookie."""
    request.app.state.session_epoch.rotate()
    request.session.clear()
    return RedirectResponse(LOGIN_PATH, status_code=303)
