"""Session bootstrap, login, logout and first-run setup API."""

from __future__ import annotations

import logging
import re
import secrets as stdlib_secrets
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, field_validator
from starlette.concurrency import run_in_threadpool

from ..admin_account import create_admin, verify_admin
from ..auth import LoginLimiter, login_keys
from ..config import Settings
from ..passwords import MIN_PASSWORD_LENGTH
from ..secrets import SETUP_TOKEN_FILENAME, remove_secret
from ..web.common import verify_csrf
from .common import ensure_admin_auth, session_payload, settings_of

logger = logging.getLogger(__name__)
router = APIRouter()

SETUP_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")


class _Credentials(BaseModel):
    @field_validator("*")
    @classmethod
    def _utf8(cls, value: str) -> str:
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise HTTPException(status_code=400, detail="Credenciais inválidas.") from exc
        return value


class LoginBody(_Credentials):
    """Administrator login credentials."""

    username: str = ""
    password: str = ""


class SetupBody(_Credentials):
    """Initial administrator credentials and setup token."""

    username: str = ""
    password: str = ""
    confirmation: str = ""
    token: str = ""


@router.get("/session")
def get_session(request: Request) -> dict:
    """Return auth state, CSRF token and app settings for the SPA shell."""
    return session_payload(request)


@router.post(
    "/login",
    responses={
        401: {"description": "credenciais inválidas"},
        429: {"description": "muitas tentativas"},
    },
)
def login(request: Request, body: LoginBody) -> dict:
    """Validate administrator credentials with the shared IP/user throttle."""
    verify_csrf(request, request.headers.get("X-CSRF-Token"))
    settings = settings_of(request)
    limiter: LoginLimiter = request.app.state.login_limiter
    keys = login_keys(request.client.host if request.client else None, body.username)
    wait = max(limiter.locked_for(key) for key in keys)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Muitas tentativas. Tente novamente em {int(wait) + 1}s.",
        )
    if verify_admin(settings, body.username, body.password):
        for key in keys:
            limiter.reset(key)
        request.session.clear()
        now = time.time()
        request.session["authenticated"] = True
        request.session["epoch"] = request.app.state.session_epoch.current()
        request.session["issued_at"] = now
        request.session["last_seen"] = now
        return session_payload(request)
    for key in keys:
        limiter.register_failure(key)
    raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")


@router.post("/logout")
def logout(request: Request) -> dict:
    """Rotate the shared session epoch and clear the cookie."""
    from .common import require_csrf  # pylint: disable=import-outside-toplevel

    ensure_admin_auth(request)
    require_csrf(request)
    request.app.state.session_epoch.rotate()
    request.session.clear()
    return {"ok": True}


def _setup_validation_error(username: str, password: str, confirmation: str) -> str | None:
    if not SETUP_USERNAME_RE.fullmatch(username):
        return "Usuário inválido: use de 3 a 64 caracteres (letras, números, ., _, -)."
    if password != confirmation:
        return "As senhas não conferem."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"A senha precisa ter pelo menos {MIN_PASSWORD_LENGTH} caracteres."
    if password == username:
        return "A senha não pode ser igual ao usuário."
    return None


def _setup_token_valid(request: Request, token: str) -> bool:
    expected = request.app.state.setup_token
    return bool(expected) and stdlib_secrets.compare_digest(token.encode("utf-8"), expected.encode("utf-8"))


def _setup_complete(
    request: Request, settings: Settings, keys: tuple[str, ...], limiter: LoginLimiter
) -> None:
    for key in keys:
        limiter.reset(key)
    request.app.state.setup_state.mark_configured()
    request.app.state.setup_token = None
    remove_secret(Path(settings.state_dir) / SETUP_TOKEN_FILENAME)
    request.app.state.session_epoch.rotate()
    request.session.clear()
    logger.warning("administrator account created through the setup screen")


@router.post(
    "/setup",
    responses={
        400: {"description": "dados de configuração inválidos"},
        409: {"description": "configuração já concluída"},
        429: {"description": "muitas tentativas"},
    },
)
async def setup(request: Request, body: SetupBody) -> dict:
    """Create the administrator account and leave setup mode."""
    verify_csrf(request, request.headers.get("X-CSRF-Token"))
    if request.app.state.setup_state.configured():
        raise HTTPException(status_code=409, detail="configuração já concluída")
    settings = settings_of(request)
    limiter: LoginLimiter = request.app.state.login_limiter
    keys = login_keys(request.client.host if request.client else None, "setup")
    wait = max(limiter.locked_for(key) for key in keys)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Muitas tentativas. Tente novamente em {int(wait) + 1}s.",
        )
    username = body.username.strip()
    validation_error = _setup_validation_error(username, body.password, body.confirmation)
    if validation_error is not None:
        raise HTTPException(status_code=400, detail=validation_error)
    if not _setup_token_valid(request, body.token):
        for key in keys:
            limiter.register_failure(key)
        raise HTTPException(status_code=400, detail="Token de configuração inválido.")
    try:
        created = await run_in_threadpool(create_admin, settings, username, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Senha inválida.") from exc
    if not created:
        request.app.state.setup_state.mark_configured()
        return {"ok": True}
    _setup_complete(request, settings, keys, limiter)
    return {"ok": True}
