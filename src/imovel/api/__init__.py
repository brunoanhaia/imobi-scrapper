"""JSON API consumed by the React UI."""

from __future__ import annotations

from fastapi import FastAPI


def include_api(app: FastAPI) -> None:
    """Register every API router under ``/api``."""
    from .backup import router as backup_router
    from .detail import router as detail_router
    from .groups import router as groups_router
    from .listings import router as listings_router
    from .saved_filters import router as saved_filters_router
    from .session import router as session_router
    from .settings import router as settings_router
    from .status import router as status_router
    from .triage import router as triage_router

    for router in (
        session_router,
        listings_router,
        detail_router,
        triage_router,
        groups_router,
        saved_filters_router,
        status_router,
        settings_router,
        backup_router,
    ):
        app.include_router(router, prefix="/api")
