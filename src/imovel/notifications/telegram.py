"""Telegram bot settings and delivery helpers."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

import httpx2
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import NotificationSettings, utcnow

TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")
CHAT_RE = re.compile(r"^(-?\d+|@\w{4,})$")
MAX_TEXT = 4096
TELEGRAM_API = "https://api.telegram.org"


class TelegramError(RuntimeError):
    """Configuration or delivery failure that is safe to show to the operator."""


@dataclass(frozen=True)
class EffectiveTelegram:
    """The configuration actually used by the digest."""

    enabled: bool
    token: str
    chat_id: str
    hour: int
    token_source: str
    env_disabled: bool

    @property
    def ready(self) -> bool:
        return bool(self.enabled and self.token and self.chat_id)


def _fernet(settings: Settings) -> Fernet | None:
    key = (settings.settings_encryption_key or "").strip()
    if not key:
        return None
    try:
        return Fernet(key.encode("ascii"))
    except ValueError as exc:
        raise TelegramError("SETTINGS_ENCRYPTION_KEY inválida; gere uma chave Fernet.") from exc


def encrypt_token(settings: Settings, token: str) -> str:
    fernet = _fernet(settings)
    if fernet is None:
        raise TelegramError(
            "Configure SETTINGS_ENCRYPTION_KEY para salvar o token no banco ou use TELEGRAM_BOT_TOKEN."
        )
    return fernet.encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(settings: Settings, ciphertext: str | None) -> str:
    if not ciphertext:
        return ""
    fernet = _fernet(settings)
    if fernet is None:
        raise TelegramError("SETTINGS_ENCRYPTION_KEY ausente; não é possível ler o token salvo.")
    try:
        return fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise TelegramError("Token salvo não pôde ser decifrado; salve novamente.") from exc


def get_row(session: Session) -> NotificationSettings:
    row = session.get(NotificationSettings, 1)
    if row is None:
        row = NotificationSettings(id=1)
        session.add(row)
        session.flush()
    return row


def effective(session: Session, settings: Settings) -> EffectiveTelegram:
    row = get_row(session)
    env_disabled = not settings.digest_enabled
    token = ""  # nosec B105 - empty default, not a credential
    token_source = "nenhum"  # nosec B105 - label, not a credential
    try:
        if row.telegram_token_ciphertext:
            token = decrypt_token(settings, row.telegram_token_ciphertext)
            token_source = "banco"  # nosec B105 - label, not a credential
        elif settings.telegram_bot_token:
            token = settings.telegram_bot_token.strip()
            token_source = "ambiente"  # nosec B105 - label, not a credential
    except TelegramError:
        token = ""  # nosec B105 - empty default, not a credential
        token_source = "erro"  # nosec B105 - label, not a credential
    chat_id = (row.telegram_chat_id or settings.telegram_chat_id or "").strip()
    hour = int(row.digest_hour if row.digest_hour is not None else settings.digest_hour)
    enabled = bool(settings.digest_enabled and row.telegram_enabled)
    return EffectiveTelegram(
        enabled=enabled,
        token=token,
        chat_id=chat_id,
        hour=hour,
        token_source=token_source,
        env_disabled=env_disabled,
    )


def validate(chat_id: str, token: str, hour: int) -> None:
    if hour < 0 or hour > 23:
        raise TelegramError("Horário deve estar entre 0 e 23.")
    if chat_id and not CHAT_RE.match(chat_id):
        raise TelegramError("Chat ID inválido; use -100... ou @canal.")
    if token and not TOKEN_RE.match(token):
        raise TelegramError("Token inválido; cole o token completo do @BotFather.")


def save(  # pylint: disable=too-many-arguments
    session: Session,
    settings: Settings,
    *,
    enabled: bool,
    chat_id: str,
    token: str,
    hour: int,
) -> NotificationSettings:
    row = get_row(session)
    token = token.strip()
    chat_id = chat_id.strip()
    validate(chat_id, token, hour)
    if token:
        row.telegram_token_ciphertext = encrypt_token(settings, token)
        row.telegram_token_hint = f"…{token[-4:]}"
    row.telegram_enabled = bool(enabled)
    row.telegram_chat_id = chat_id or None
    row.digest_hour = int(hour)
    row.updated_at = utcnow()
    session.flush()
    return row


def remove_token(session: Session) -> None:
    row = get_row(session)
    row.telegram_token_ciphertext = None
    row.telegram_token_hint = None
    row.telegram_enabled = False
    row.updated_at = utcnow()
    session.flush()


def _chunks(text: str) -> Iterator[str]:
    # Keep complete digest lines together whenever they fit in a message.
    while len(text) > MAX_TEXT:
        end = text.rfind("\n", 0, MAX_TEXT) + 1 or MAX_TEXT
        yield text[:end]
        text = text[end:]
    yield text


def _check_response(response: httpx2.Response) -> None:
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    if response.status_code == 200 and body.get("ok") is True:
        return
    description = str(body.get("description") or "")[:160]
    raise TelegramError(f"Telegram recusou o envio (HTTP {response.status_code}): {description}")


def send_message(
    token: str,
    chat_id: str,
    text: str,
    transport: httpx2.BaseTransport | None = None,
) -> None:
    """Send every chunk in order or raise a safe delivery error."""
    if not token or not chat_id:
        raise TelegramError("Token ou chat ID não configurado.")
    try:
        with httpx2.Client(timeout=15.0, transport=transport) as client:
            for chunk in _chunks(text):
                payload = {"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True}
                response = client.post(f"{TELEGRAM_API}/bot{token}/sendMessage", json=payload)
                _check_response(response)
    except httpx2.HTTPError as exc:
        raise TelegramError(f"Falha de rede ao falar com o Telegram: {type(exc).__name__}") from exc


def test(session: Session, settings: Settings, transport: httpx2.BaseTransport | None = None) -> None:
    row = get_row(session)
    current = effective(session, settings)
    if current.env_disabled:
        raise TelegramError("Envio ao Telegram desativado no ambiente.")
    if not current.token or not current.chat_id:
        raise TelegramError("Configure token e chat ID antes de testar.")
    send_message(current.token, current.chat_id, "Teste do imovel-scrapper: bot configurado.", transport)
    row.last_test_at = utcnow()
    row.last_test_ok = True
    row.last_test_error = None
    session.flush()


def mark_test_failure(session: Session, error: str) -> None:
    row = get_row(session)
    row.last_test_at = utcnow()
    row.last_test_ok = False
    row.last_test_error = error[:200]
    session.flush()


def describe_last_test(row: NotificationSettings) -> str:
    if row.last_test_at is None:
        return "nunca testado"
    when: datetime = row.last_test_at
    return f"{when:%d/%m/%Y %H:%M} — {'ok' if row.last_test_ok else 'falhou'}"
