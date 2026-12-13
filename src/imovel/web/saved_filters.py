"""Saved filter strings for the triage list."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select, update

from ..db import session_scope
from ..models import SavedFilter
from .common import ensure_auth, require_csrf, settings_of

router = APIRouter()
HOME = "/novos"


def list_saved(session) -> list[SavedFilter]:
    """Return saved filters sorted by name, or an empty list if none exist."""
    return list(session.scalars(select(SavedFilter).order_by(SavedFilter.name)))


def default_query(session) -> str | None:
    """Return the default filter query, or None if no default exists."""
    row = session.scalar(select(SavedFilter).where(SavedFilter.is_default.is_(True)).limit(1))
    return row.query if row else None


@router.post("/buscas")
def create_saved(
    request: Request,
    name: str = Form(""),
    query: str = Form(""),
    is_default: bool = Form(False),
    _csrf: Annotated[None, Depends(require_csrf)] = None,
) -> RedirectResponse:
    """Save the current filter string under a short name."""
    ensure_auth(request)
    settings = settings_of(request)
    clean_name = name.strip()[:120]
    if not clean_name:
        return RedirectResponse(HOME, status_code=303)
    with session_scope(settings) as session:
        if is_default:
            session.execute(update(SavedFilter).values(is_default=False))
        session.add(SavedFilter(name=clean_name, query=query.strip(), is_default=is_default))
    target = f"{HOME}?{query}" if query else HOME
    return RedirectResponse(target, status_code=303)


@router.post("/buscas/{filter_id}/excluir")
def delete_saved(
    filter_id: int, request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> RedirectResponse:
    """Delete a saved filter."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        row = session.get(SavedFilter, filter_id)
        if row is not None:
            session.delete(row)
    return RedirectResponse(HOME, status_code=303)


@router.post("/buscas/{filter_id}/padrao")
def make_default(
    filter_id: int, request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> RedirectResponse:
    """Make one saved filter the default for ``/novos``."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        session.execute(update(SavedFilter).values(is_default=False))
        row = session.get(SavedFilter, filter_id)
        if row is not None:
            row.is_default = True
    return RedirectResponse(HOME, status_code=303)
