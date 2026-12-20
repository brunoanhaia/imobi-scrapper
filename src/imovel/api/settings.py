"""Telegram settings API."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from ..db import session_scope
from ..models import DigestRun
from ..notifications import telegram
from .common import _timestamp, ensure_admin_auth, require_csrf, settings_of

router = APIRouter()


class TelegramBody(BaseModel):
    """Telegram configuration request."""

    enabled: bool = False
    chat_id: str = ""
    token: str = ""
    hour: int = 8


def _digest_payload(digest: DigestRun | None) -> dict | None:
    if digest is None:
        return None
    return {
        "created_at": _timestamp(digest.created_at),
        "channel": digest.channel,
        "status": digest.status,
        "error": digest.error,
    }


def _payload(session, settings) -> dict:
    row = telegram.get_row(session)
    current = telegram.effective(session, settings)
    digest = session.scalar(select(DigestRun).order_by(DigestRun.id.desc()).limit(1))
    return {
        "enabled": bool(row.telegram_enabled),
        "chat_id": row.telegram_chat_id or "",
        "hint": row.telegram_token_hint or "",
        "token_source": current.token_source,
        "hour": current.hour,
        "ready": current.ready,
        "env_disabled": current.env_disabled,
        "last_test": telegram.describe_last_test(row),
        "digest": _digest_payload(digest),
        "tz": settings.tz,
    }


def _render(request: Request, message: str | None = None, error: str | None = None) -> dict:
    settings = settings_of(request)
    with session_scope(settings) as session:
        data = _payload(session, settings)
    data["message"] = message
    data["error"] = error
    return data


@router.get("/settings/telegram")
def get_telegram(request: Request) -> dict:
    """Show the bot status and configuration."""
    ensure_admin_auth(request)
    return _render(request)


@router.put("/settings/telegram", responses={400: {"description": "configuração inválida"}})
def save_telegram(request: Request, body: TelegramBody) -> dict:
    """Persist enabled/chat/token/hour; the token is encrypted at rest."""
    ensure_admin_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    try:
        with session_scope(settings) as session:
            telegram.save(
                session,
                settings,
                enabled=body.enabled,
                chat_id=body.chat_id,
                token=body.token,
                hour=body.hour,
            )
    except telegram.TelegramError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _render(request, message="Configuração salva.")


@router.post(
    "/settings/telegram/test", responses={400: {"description": "envio de teste falhou"}}
)
def test_telegram(request: Request) -> dict:
    """Send a one-off message so the operator can validate the bot."""
    ensure_admin_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    error: str | None = None
    with session_scope(settings) as session:
        try:
            telegram.test(session, settings)
        except telegram.TelegramError as exc:
            error = str(exc)
            telegram.mark_test_failure(session, error)
            session.flush()
    if error is not None:
        raise HTTPException(status_code=400, detail=error)
    return _render(request, message="Teste enviado.")


@router.post("/settings/telegram/disable")
def disable_telegram(request: Request) -> dict:
    """Disable sending while keeping the saved token for a later re-enable."""
    ensure_admin_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        row = telegram.get_row(session)
        row.telegram_enabled = False
    return _render(request, message="Envio desativado.")


@router.delete("/settings/telegram/token")
def remove_telegram_token(request: Request) -> dict:
    """Delete the stored token and disable sending."""
    ensure_admin_auth(request)
    require_csrf(request)
    settings = settings_of(request)
    with session_scope(settings) as session:
        telegram.remove_token(session)
    return _render(request, message="Token removido.")
