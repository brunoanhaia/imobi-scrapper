"""FastAPI application wiring: React SPA shell, JSON API, image proxy and sqladmin.

The React app is served from ``web/dist`` and fetches everything under ``/api``. Authentication
reuses the admin credentials and the ``session`` cookie, so one login covers both.
"""

from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import urlsplit

import httpx2
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..admin_account import SetupState, initialize_setup
from ..app_settings import ensure_app_settings
from ..auth import LoginLimiter, SharedLoginLimiter
from ..backup import BackupManager
from ..config import Settings
from ..imaging import ImageProxy
from ..netguard import PinnedTransport, guarded_event_hooks
from ..sessions import DATABASE_EPOCH_FILENAME, EPOCH_FILENAME, SessionEpoch
from .common import BASE_DIR, DATABASE_EPOCH_HEADER, RESTORED_DATABASE, settings_of
from .export_routes import router as export_router
from .image_routes import router as image_router
from .security import (
    ADMIN_BODY_LIMIT,
    UNSAFE_METHODS,
    WEB_BODY_LIMIT,
    RequestGuardMiddleware,
    SessionIdleMiddleware,
    SetupGuardMiddleware,
)

logger = logging.getLogger(__name__)

DIST_DIR = BASE_DIR / "dist"
INDEX_HTML = DIST_DIR / "index.html"
SPA_ROUTES = (
    "/",
    "/login",
    "/setup",
    "/novos",
    "/interessados",
    "/talvez",
    "/descartados",
    "/deck",
    "/imovel/{listing_id}",
    "/status",
    "/configuracoes/telegram",
    "/backup",
)

router = APIRouter()
_settings = settings_of


def _safe_next(value: str) -> str:
    """Compatibility wrapper for tests/extensions that import it from the package."""
    from .state import safe_next  # pylint: disable=import-outside-toplevel

    return safe_next(value)


def _listing_lock(listing_id: int):
    """Compatibility wrapper for the keyset lock helper."""
    from ..api.listings import _listing_lock as impl  # pylint: disable=import-outside-toplevel

    return impl(listing_id)


def _revalidate_off_request(
    settings: Settings,
    listing_id: int,
    backup: BackupManager,
    client=None,
) -> None:
    """Compatibility wrapper for the background link check."""
    from ..api.listings import (  # pylint: disable=import-outside-toplevel
        _revalidate_off_request as impl,
    )

    return impl(settings, listing_id, backup, client)


def _spa(_request: Request) -> Response:
    if not INDEX_HTML.is_file():
        return HTMLResponse(
            "<h1>Frontend não compilado</h1><p>Execute <code>npm run build</code> em "
            "<code>frontend/</code>.</p>",
            status_code=503,
        )
    response = FileResponse(INDEX_HTML, media_type="text/html")
    response.headers["Cache-Control"] = "no-store"
    return response


for _spa_path in SPA_ROUTES:
    router.add_api_route(_spa_path, _spa, methods=["GET"], include_in_schema=False)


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
# application CSP without weakening the SPA.
NO_SECURITY_HEADERS_PREFIXES = ("/admin", "/docs", "/redoc", "/openapi.json")
INVALID_ORIGIN = "Origem inválida"
BACKUP_UPLOAD_PATHS = {"/backup/restore", "/api/backup/restore"}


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
            path.startswith("/api/backup")
            or path.startswith("/api/session")
            or path.startswith("/assets")
            or path.startswith("/static")
            or path in {"/healthz", "/setup", "/backup"}
            or (path == "/login" and request.method == "GET")
        )
        if (manager.maintenance.is_set() or manager.flag.exists()) and not allowed:
            if path.startswith("/api/"):
                return JSONResponse(
                    {"detail": "Restauração de backup em andamento. Tente novamente em instantes."},
                    status_code=503,
                )
            return HTMLResponse(
                "<h1>Manutenção</h1><p>Restauração de backup em andamento. "
                "Tente novamente em instantes.</p>",
                status_code=503,
            )
        return await call_next(request)

    return middleware


def _request_too_large(request: Request) -> bool:
    """Cap write bodies; backup uploads have their own limit."""
    if request.url.path in BACKUP_UPLOAD_PATHS:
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
        return False
    return True


DATABASE_EPOCH_SKIP = {"/api/login", "/api/setup", "/api/logout"}


def _database_epoch_guard():
    """Reject writes from a tab whose session predates the latest database restore."""

    async def middleware(request: Request, call_next):
        if request.method in UNSAFE_METHODS and request.url.path not in DATABASE_EPOCH_SKIP:
            provided = request.headers.get(DATABASE_EPOCH_HEADER)
            if provided and provided != request.app.state.database_epoch.current():
                return JSONResponse({"detail": RESTORED_DATABASE}, status_code=409)
        return await call_next(request)

    return middleware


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
    login_limiter: LoginLimiter | SharedLoginLimiter | None = None,
    session_epoch: SessionEpoch | None = None,
    setup_state: SetupState | None = None,
) -> None:
    epoch = session_epoch or SessionEpoch(Path(settings.state_dir) / EPOCH_FILENAME)
    database_epoch = SessionEpoch(Path(settings.state_dir) / DATABASE_EPOCH_FILENAME)
    state = setup_state or initialize_setup(settings)
    ensure_app_settings(settings)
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
    app.state.database_epoch = database_epoch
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
    from ..api import include_api  # pylint: disable=import-outside-toplevel

    include_api(app)
    app.include_router(export_router)
    app.include_router(image_router)
    app.middleware("http")(_database_epoch_guard())
    app.middleware("http")(_csrf_origin_guard(settings))
    app.middleware("http")(_security_headers(settings))
    app.state.image_proxy = ImageProxy(settings, cache_dir=Path(settings.images_cache_dir))
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    if (DIST_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")
    app.include_router(router)
