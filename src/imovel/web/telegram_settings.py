"""Authenticated screen to configure and disable the Telegram bot."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from ..db import session_scope
from ..models import DigestRun
from ..notifications import telegram
from .common import ensure_auth, require_csrf, settings_of, templates

router = APIRouter()


def _render(request: Request, error: str | None = None, message: str | None = None) -> HTMLResponse:
    settings = settings_of(request)
    with session_scope(settings) as session:
        row = telegram.get_row(session)
        current = telegram.effective(session, settings)
        digest = session.scalar(select(DigestRun).order_by(DigestRun.id.desc()).limit(1))
        hint = row.telegram_token_hint
        token_source = current.token_source
        last_test = telegram.describe_last_test(row)
    return templates.TemplateResponse(
        request,
        "settings_telegram.html",
        {
            "request": request,
            "row": row,
            "current": current,
            "hint": hint,
            "token_source": token_source,
            "last_test": last_test,
            "digest": digest,
            "error": error,
            "message": message,
            "title": "Telegram",
        },
    )


@router.get("/configuracoes/telegram", response_class=HTMLResponse)
def telegram_page(request: Request) -> HTMLResponse:
    """Show the bot status and configuration form."""
    ensure_auth(request)
    return _render(request)


@router.post("/configuracoes/telegram", response_class=HTMLResponse)
def save_telegram(
    request: Request,
    enabled: bool = Form(False),
    chat_id: str = Form(""),
    token: str = Form(""),
    hour: int = Form(8),
    _csrf: Annotated[None, Depends(require_csrf)] = None,
) -> HTMLResponse:
    """Persist enabled/chat/token/hour; the token is encrypted at rest."""
    ensure_auth(request)
    settings = settings_of(request)
    try:
        with session_scope(settings) as session:
            telegram.save(
                session,
                settings,
                enabled=enabled,
                chat_id=chat_id,
                token=token,
                hour=hour,
            )
    except telegram.TelegramError as exc:
        return _render(request, error=str(exc))
    return _render(request, message="Configuração salva.")


@router.post("/configuracoes/telegram/testar", response_class=HTMLResponse)
def test_telegram(
    request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> HTMLResponse:
    """Send a one-off message so the operator can validate the bot."""
    ensure_auth(request)
    settings = settings_of(request)
    error = None
    with session_scope(settings) as session:
        try:
            telegram.test(session, settings)
        except telegram.TelegramError as exc:
            error = str(exc)
            telegram.mark_test_failure(session, error)
    if error is not None:
        return _render(request, error=error)
    return _render(request, message="Teste enviado.")


@router.post("/configuracoes/telegram/desativar")
def disable_telegram(
    request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> RedirectResponse:
    """Disable sending while keeping the saved token for a later re-enable."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        row = telegram.get_row(session)
        row.telegram_enabled = False
    return RedirectResponse("/configuracoes/telegram", status_code=303)


@router.post("/configuracoes/telegram/token/remover")
def remove_telegram_token(
    request: Request, _csrf: Annotated[None, Depends(require_csrf)]
) -> RedirectResponse:
    """Delete the stored token and disable sending."""
    ensure_auth(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        telegram.remove_token(session)
    return RedirectResponse("/configuracoes/telegram", status_code=303)
