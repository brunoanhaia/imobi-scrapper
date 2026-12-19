"""Saved filter API and shared helpers."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select, update

from ..db import session_scope
from ..models import SavedFilter
from .common import ensure_auth, require_csrf, settings_of

router = APIRouter()


def list_saved(session) -> list[SavedFilter]:
    """Return saved filters sorted by name."""
    return list(session.scalars(select(SavedFilter).order_by(SavedFilter.name)))


def default_query(session) -> str | None:
    """Return the default filter query, or None if no default exists."""
    row = session.scalar(select(SavedFilter).where(SavedFilter.is_default.is_(True)).limit(1))
    return row.query if row else None


class SavedFilterBody(BaseModel):
    """Named listing filters to save."""

    name: str = ""
    query: str = ""
    is_default: bool = False


@router.post("/saved-filters", responses={400: {"description": "nome inválido"}})
def create_saved(request: Request, body: SavedFilterBody) -> dict:
    """Save the current filter string under a short name."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    clean_name = body.name.strip()[:120]
    if not clean_name:
        raise HTTPException(status_code=400, detail="informe um nome")
    with session_scope(settings) as session:
        if body.is_default:
            session.execute(update(SavedFilter).values(is_default=False))
        row = SavedFilter(
            name=clean_name,
            query=body.query.strip(),
            is_default=body.is_default,
        )
        session.add(row)
        session.flush()
        return {
            "id": row.id,
            "name": row.name,
            "query": row.query,
            "is_default": row.is_default,
        }


@router.delete("/saved-filters/{filter_id}")
def delete_saved(filter_id: int, request: Request) -> dict:
    """Delete a saved filter."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        row = session.get(SavedFilter, filter_id)
        if row is not None:
            session.delete(row)
    return {"ok": True}


@router.post("/saved-filters/{filter_id}/default", responses={404: {"description": "busca não encontrada"}})
def make_default(filter_id: int, request: Request) -> dict:
    """Make one saved filter the default for ``/novos``."""
    ensure_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        session.execute(update(SavedFilter).values(is_default=False))
        row = session.get(SavedFilter, filter_id)
        if row is None:
            raise HTTPException(status_code=404, detail="busca não encontrada")
        row.is_default = True
    return {"ok": True}
