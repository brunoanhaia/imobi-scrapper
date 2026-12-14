"""Server-rendered triage interface (HTMX + Jinja2), mobile first."""
# Mounted on the same FastAPI app as the ``sqladmin`` back office. Authentication reuses the
# admin credentials and the ``session`` cookie, so one login covers both.

from __future__ import annotations

import logging
import re
import secrets as stdlib_secrets
from pathlib import Path
from urllib.parse import urlsplit

import httpx2
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..admin_account import SetupState, create_admin, initialize_setup
from ..auth import LoginLimiter, login_keys
from ..backup import BackupManager
from ..config import Settings
from ..imaging import ImageProxy
from ..netguard import PinnedTransport, guarded_event_hooks
from ..passwords import MIN_PASSWORD_LENGTH
from ..secrets import SETUP_TOKEN_FILENAME, remove_secret
from ..sessions import EPOCH_FILENAME, SessionEpoch
from .auth_routes import LOGIN_PATH
from .auth_routes import router as auth_router
from .backup_routes import router as backup_router
from .common import (
    BASE_DIR,
    csrf_token,
    settings_of,
    templates,
    verify_csrf,
)
from .detail_routes import router as detail_router
from .export_routes import router as export_router
from .groups import router as groups_router
from .image_routes import router as image_router
from .listings_routes import router as listings_router
from .notes import router as notes_router
from .saved_filters import router as saved_filters_router
from .security import (
    ADMIN_BODY_LIMIT,
    UNSAFE_METHODS,
    WEB_BODY_LIMIT,
    RequestGuardMiddleware,
    SessionIdleMiddleware,
    SetupGuardMiddleware,
)
from .status import router as status_router
from .telegram_settings import router as telegram_router
from .triage_routes import router as triage_router

logger = logging.getLogger(__name__)

SETUP_TEMPLATE = "setup.html"
SETUP_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
PLACEHOLDER_SVG = (BASE_DIR / "static" / "placeholder.svg").read_bytes()



router = APIRouter()
_settings = settings_of


def _safe_next(value: str) -> str:
    """Compatibility wrapper for tests/extensions that import it from the package."""
    from .state import safe_next  # pylint: disable=import-outside-toplevel

    return safe_next(value)


def _listing_lock(listing_id: int):
    """Compatibility wrapper for the keyset lock helper."""
    from .listings_routes import _listing_lock as impl  # pylint: disable=import-outside-toplevel

    return impl(listing_id)


def _revalidate_off_request(settings: Settings, listing_id: int, backup: BackupManager) -> None:
    """Compatibility wrapper for the background link check."""
    from .listings_routes import (  # pylint: disable=import-outside-toplevel
        _revalidate_off_request as impl,
    )

    return impl(settings, listing_id, backup)


# --------------------------------------------------------------------------- auth


def _setup_validation_error(username: str, password: str, confirmation: str) -> str | None:
    """Return the first validation message for the setup form, or ``None``."""
    if not SETUP_USERNAME_RE.fullmatch(username):
        return "Usuário inválido: use de 3 a 64 caracteres (letras, números, ., _, -)."
    if password != confirmation:
        return "As senhas não conferem."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"A senha precisa ter pelo menos {MIN_PASSWORD_LENGTH} caracteres."
    if password == username:
        return "A senha não pode ser igual ao usuário."
    return None


def _setup_error(
    request: Request, message: str, username: str = "", status_code: int = 400
) -> Response:
    response = templates.TemplateResponse(
        request,
        SETUP_TEMPLATE,
        {
            "csrf": csrf_token(request),
            "error": message,
            "username": username,
            "min_password": MIN_PASSWORD_LENGTH,
        },
        status_code=status_code,
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request) -> Response:
    """Render the one-time administrator setup form."""
    if request.app.state.setup_state.configured():
        return RedirectResponse(LOGIN_PATH, status_code=303)
    response = templates.TemplateResponse(
        request,
        SETUP_TEMPLATE,
        {
            "csrf": csrf_token(request),
            "error": None,
            "username": "",
            "min_password": MIN_PASSWORD_LENGTH,
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _setup_values(form) -> tuple[str, str, str, str, str]:
    """Extract the setup form values without trusting their types."""
    return (
        str(form.get("csrf") or ""),
        str(form.get("username") or ""),
        str(form.get("password") or ""),
        str(form.get("confirmation") or ""),
        str(form.get("token") or ""),
    )


def _setup_token_valid(request: Request, token: str) -> bool:
    expected = request.app.state.setup_token
    return bool(expected) and stdlib_secrets.compare_digest(
        token.encode("utf-8"), expected.encode("utf-8")
    )


def _setup_complete(
    request: Request,
    settings: Settings,
    username: str,
    keys: tuple[str, ...],
    limiter: LoginLimiter,
) -> None:
    for key in keys:
        limiter.reset(key)
    request.app.state.setup_state.mark_configured()
    request.app.state.setup_token = None
    remove_secret(Path(settings.state_dir) / SETUP_TOKEN_FILENAME)
    request.app.state.session_epoch.rotate()
    request.session.clear()
    logger.warning("administrator account %s created through the setup screen", username)


@router.post("/setup", response_class=HTMLResponse)
async def setup(request: Request) -> Response:
    """Create the administrator account and leave setup mode."""
    form = await request.form()
    csrf, username, password, confirmation, token = _setup_values(form)
    verify_csrf(request, csrf)
    if request.app.state.setup_state.configured():
        return RedirectResponse(LOGIN_PATH, status_code=303)

    settings = _settings(request)
    limiter: LoginLimiter = request.app.state.login_limiter
    keys = login_keys(request.client.host if request.client else None, "setup")
    wait = max(limiter.locked_for(key) for key in keys)
    if wait > 0:
        return _setup_error(
            request,
            f"Muitas tentativas. Tente novamente em {int(wait) + 1}s.",
            username,
            status_code=429,
        )

    username = username.strip()
    validation_error = _setup_validation_error(username, password, confirmation)
    if validation_error is not None:
        return _setup_error(request, validation_error, username)
    if not _setup_token_valid(request, token):
        for key in keys:
            limiter.register_failure(key)
        return _setup_error(request, "Token de configuração inválido.", username)

    try:
        created = await run_in_threadpool(create_admin, settings, username, password)
    except ValueError:
        return _setup_error(request, "Senha inválida.", username)
    if not created:
        request.app.state.setup_state.mark_configured()
        return RedirectResponse(LOGIN_PATH, status_code=303)

    _setup_complete(request, settings, username, keys, limiter)
    return RedirectResponse(LOGIN_PATH, status_code=303)






SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    ),
}
# sqladmin and the generated API docs ship inline scripts of their own; keep them out of the
# application CSP without weakening the triage UI.
NO_SECURITY_HEADERS_PREFIXES = ("/admin", "/docs", "/redoc", "/openapi.json")


INVALID_ORIGIN = "Origem inválida"


def _maintenance_guard(manager: BackupManager):
    """Block the UI while a backup restore is running."""

    async def middleware(request: Request, call_next):
        path = request.url.path
        if path == "/readyz":
            if manager.maintenance.is_set() or manager.flag.exists():
                return JSONResponse(
                    {"status": "unavailable", "reason": "backup restore in progress"},
                    status_code=503,
                )
            return await call_next(request)
        allowed = (
            path.startswith("/backup")
            or path.startswith("/static")
            or path in {"/healthz", "/setup"}
            or (path == "/login" and request.method == "GET")
        )
        if (manager.maintenance.is_set() or manager.flag.exists()) and not allowed:
            return HTMLResponse(
                "<h1>Manutenção</h1><p>Restauração de backup em andamento. "
                "Tente novamente em instantes.</p>",
                status_code=503,
            )
        return await call_next(request)

    return middleware


def _request_too_large(request: Request) -> bool:
    """Cap write bodies; backup uploads have their own limit."""
    if request.url.path.startswith("/backup"):
        return False
    limit = ADMIN_BODY_LIMIT if request.url.path.startswith("/admin") else WEB_BODY_LIMIT
    length = request.headers.get("content-length", "")
    return length.isdigit() and int(length) > limit


def _origin_allowed(request: Request, allowed_origins: set[str]) -> bool:
    """Apply the Origin and Fetch Metadata checks to a write request."""
    site = request.headers.get("sec-fetch-site", "").lower()
    origin = request.headers.get("origin")
    if site == "cross-site":
        return False
    if origin and origin != "null":
        host = request.headers.get("host", "").lower()
        return urlsplit(origin).netloc.lower() in {host, *allowed_origins}
    if origin == "null" and site not in {"same-origin", "none"}:
        # A sandboxed frame can report a null origin; Fetch Metadata still separates
        # same-origin submissions.
        return False
    return True


def _csrf_origin_guard(settings: Settings):
    """Reject oversized bodies and cross-site writes (sqladmin has no token)."""
    allowed_origins = {host.lower() for host in settings.allowed_host_list}

    async def middleware(request: Request, call_next):
        if request.method in UNSAFE_METHODS:
            if _request_too_large(request):
                return HTMLResponse("Requisição muito grande", status_code=413)
            if not _origin_allowed(request, allowed_origins):
                return HTMLResponse(INVALID_ORIGIN, status_code=403)
        return await call_next(request)

    return middleware


def _security_headers(settings: Settings):
    """Attach the baseline headers; skip CSP only for the admin and API docs."""

    async def middleware(request: Request, call_next):
        response = await call_next(request)
        skip_csp = request.url.path.startswith(NO_SECURITY_HEADERS_PREFIXES)
        for name, value in SECURITY_HEADERS.items():
            if skip_csp and name == "Content-Security-Policy":
                continue
            response.headers.setdefault(name, value)
        if settings.session_https_only:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    return middleware


def build_web(
    app: FastAPI,
    settings: Settings,
    login_limiter: LoginLimiter | None = None,
    session_epoch: SessionEpoch | None = None,
    setup_state: SetupState | None = None,
) -> None:
    epoch = session_epoch or SessionEpoch(Path(settings.state_dir) / EPOCH_FILENAME)
    state = setup_state or initialize_setup(settings)
    app.add_middleware(
        SessionIdleMiddleware,
        epoch=epoch,
        idle_seconds=settings.session_idle_seconds,
        max_age_seconds=settings.session_max_age_seconds,
    )
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.admin_secret_key,
        session_cookie=settings.session_cookie,
        max_age=settings.session_max_age_seconds,
        same_site="lax",
        https_only=settings.session_https_only,
    )
    app.add_middleware(RequestGuardMiddleware, secure=settings.session_https_only)
    # Outside the CSRF/session stack: an unconfigured app must redirect before any admin
    # form validation runs. The setup page itself is allowed through to the inner stack.
    app.add_middleware(SetupGuardMiddleware, state=state)
    manager = BackupManager(settings)
    # Inner to TrustedHost: the host check still runs before the maintenance response.
    app.middleware("http")(_maintenance_guard(manager))
    if settings.allowed_host_list:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
    app.state.settings = settings
    app.state.backup = manager
    app.state.session_epoch = epoch
    app.state.login_limiter = login_limiter or LoginLimiter()
    app.state.detail_client = httpx2.Client(
        headers={
            "User-Agent": settings.user_agent,
            "Accept-Language": "pt-BR,pt;q=0.9",
        },
        follow_redirects=True,
        timeout=settings.request_timeout,
        transport=PinnedTransport(),
        event_hooks=guarded_event_hooks(),
    )
    app.include_router(auth_router)
    app.include_router(backup_router)
    app.include_router(detail_router)
    app.include_router(listings_router)
    app.include_router(triage_router)
    app.include_router(export_router)
    app.include_router(image_router)
    app.include_router(status_router)
    app.include_router(telegram_router)
    app.include_router(notes_router)
    app.include_router(saved_filters_router)
    app.include_router(groups_router)
    app.middleware("http")(_csrf_origin_guard(settings))
    app.middleware("http")(_security_headers(settings))
    app.state.image_proxy = ImageProxy(settings, cache_dir=Path(settings.images_cache_dir))
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    app.include_router(router)
