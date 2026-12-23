"""CSV/JSON export endpoints."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse

from ..config import Settings
from ..db import streaming_session
from ..export import SCOPES, iter_csv, iter_json
from ..querying import Filters
from .common import ensure_auth, settings_of

router = APIRouter()


def _scope(request: Request) -> str:
    scope = request.query_params.get("scope") or "todos"
    return scope if scope in SCOPES else "todos"


def _csv_stream(settings: Settings, filters: Filters, scope: str) -> Iterator[str]:
    with streaming_session(settings) as session:
        yield "\ufeff"
        yield from iter_csv(session, filters, scope)


def _json_stream(settings: Settings, filters: Filters, scope: str) -> Iterator[str]:
    with streaming_session(settings) as session:
        yield from iter_json(session, filters, scope)


@router.get("/export.csv")
def export_csv(request: Request) -> Response:
    """Every field of every matching listing, as CSV (pt-BR friendly: ';' + BOM)."""
    ensure_auth(request)
    settings = settings_of(request)
    filters = Filters.from_params(request.query_params)
    return StreamingResponse(
        _csv_stream(settings, filters, _scope(request)),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="imoveis.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get("/export.json")
def export_json(request: Request) -> Response:
    """Same data as the CSV, as JSON."""
    ensure_auth(request)
    settings = settings_of(request)
    filters = Filters.from_params(request.query_params)
    return StreamingResponse(
        _json_stream(settings, filters, _scope(request)),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="imoveis.json"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
