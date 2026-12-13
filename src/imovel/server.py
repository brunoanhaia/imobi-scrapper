"""FastAPI application: triage UI (web) + sqladmin back office + health endpoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import __version__
from .admin import build_admin
from .auth import SharedLoginLimiter
from .config import Settings, get_settings
from .db import ensure_schema, init_engine, session_scope
from .sessions import EPOCH_FILENAME, SessionEpoch
from .web import build_web

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Close the long-lived HTTP clients when the application shuts down."""
    try:
        yield
    finally:
        for name in ("detail_client", "image_proxy"):
            resource = getattr(app.state, name, None)
            if resource is not None:
                resource.close()


def _warn_if_superuser(engine) -> None:
    """Nudge operators toward the least-privilege role when Postgres is used."""
    if engine.dialect.name != "postgresql":
        return
    try:
        with engine.connect() as connection:
            superuser = connection.scalar(
                text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            )
    except Exception:  # noqa: BLE001 - diagnostics must never block startup
        return
    if superuser:
        logger.warning(
            "database role is a superuser; set APP_DB_USER/APP_DB_PASSWORD to use the "
            "least-privilege role (see docs/deploy-dockhand.md)"
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logger.info("imovel-scrapper %s starting", __version__)
    engine = init_engine(settings)
    ensure_schema(settings)
    _warn_if_superuser(engine)

    # The interactive docs enumerate every route; keep them for local development only.
    public = bool(settings.allowed_hosts)
    app = FastAPI(
        title="imovel-scrapper",
        version=__version__,
        lifespan=_lifespan,
        docs_url=None if public else "/docs",
        redoc_url=None if public else "/redoc",
        openapi_url=None if public else "/openapi.json",
    )
    rate_limiter = SharedLoginLimiter(Path(settings.state_dir) / "login_limiter.json")
    session_epoch = SessionEpoch(Path(settings.state_dir) / EPOCH_FILENAME)
    app.state.login_limiter = rate_limiter
    app.state.session_epoch = session_epoch
    build_admin(app, engine, settings, rate_limiter, session_epoch)
    build_web(app, settings, rate_limiter, session_epoch)

    @app.get("/version", tags=["ops"])
    def version() -> dict[str, str]:
        return {"version": __version__}

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", tags=["ops"])
    def readyz() -> JSONResponse:
        """Readiness: unlike liveness, this fails when the database is unreachable."""
        try:
            with session_scope(settings) as session:
                session.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001 - any database failure means "not ready"
            return JSONResponse(
                {"status": "unavailable", "version": __version__}, status_code=503
            )
        return JSONResponse({"status": "ready", "version": __version__})

    return app
