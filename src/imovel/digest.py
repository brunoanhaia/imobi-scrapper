"""Daily Telegram digest built from the local database."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import Settings
from .db import session_scope
from .health import degraded_sources, source_health
from .insights import price_drops
from .models import DigestRun, Listing, PriceHistory, Triage, utcnow
from .notifications import telegram

# Stable across processes; namespace this lock to Telegram digests.
_DIGEST_LOCK_KEY = 0x494D4F56454C


def _listing_link(listing: Listing, settings: Settings) -> str:
    host = next((part.strip() for part in settings.allowed_hosts.split(",") if part.strip()), "")
    base = f"https://{host}" if host else "http://localhost:8000"
    return f"{base}/imovel/{listing.id}"


def _line(listing: Listing, settings: Settings) -> str:
    price = f"R$ {Decimal(listing.price):,.0f}".replace(",", ".") if listing.price else "sem preço"
    where = listing.neighborhood or "Rio Claro"
    title = (listing.title or "").strip()[:120]
    link = _listing_link(listing, settings)
    parts = ["- " + price]
    if title:
        parts.append(title)
    parts.extend([where, listing.property_type or "imóvel", link])
    return " · ".join(parts)


def _new_listings(session: Session, since: datetime) -> list[Listing]:
    return list(
        session.scalars(
            select(Listing)
            .where(Listing.is_active.is_(True), Listing.first_seen_at >= since)
            .order_by(Listing.first_seen_at.desc())
            .limit(15)
        )
    )


def _dropped(
    session: Session, since: datetime
) -> tuple[list[Listing], dict[int, tuple[Decimal, Decimal]]]:
    changed_ids = list(
        session.scalars(
            select(PriceHistory.listing_id)
            .where(PriceHistory.seen_at >= since)
            .group_by(PriceHistory.listing_id)
        )
    )
    drops = price_drops(session, changed_ids)
    if not drops:
        return [], {}
    listings = list(
        session.scalars(
            select(Listing).where(Listing.id.in_(list(drops)[:15])).order_by(Listing.price.asc())
        )
    )
    return listings, drops


def _dead_interested(session: Session) -> list[Listing]:
    return list(
        session.scalars(
            select(Listing)
            .join(Triage, Triage.listing_id == Listing.id)
            .where(Triage.interested == "yes", Listing.is_active.is_(False))
            .limit(10)
        )
    )


@dataclass(frozen=True)
class DigestContent:
    """Everything the formatter needs, grouped to keep the call small."""

    since: datetime
    new_listings: list[Listing]
    dropped: list[Listing]
    drops: dict[int, tuple[Decimal, Decimal]]
    dead: list[Listing]
    health: list[dict]


def _format(content: DigestContent, settings: Settings) -> str:
    lines = [f"Imóveis Rio Claro — resumo de {content.since:%d/%m %H:%M}", ""]
    lines.append(f"Novos imóveis: {len(content.new_listings)}")
    lines.extend(_line(listing, settings) for listing in content.new_listings)
    if content.dropped:
        lines.extend(["", f"Quedas de preço: {len(content.dropped)}"])
        for listing in content.dropped:
            previous, current = content.drops[listing.id]
            prices = f"R$ {Decimal(previous):,.0f} → R$ {Decimal(current):,.0f}".replace(",", ".")
            where = listing.neighborhood or "Rio Claro"
            lines.append(f"- {prices} · {where} · {_listing_link(listing, settings)}")
    if content.dead:
        lines.extend(["", f"Interessados fora do ar: {len(content.dead)}"])
        lines.extend(f"- {_listing_link(listing, settings)}" for listing in content.dead)
    if content.health:
        lines.extend(["", "Fontes com problema:"])
        lines.extend(f"- {row['name']}: {row['verdict']}" for row in content.health)
    if len(lines) <= 3:
        lines.append("Nenhuma novidade no período.")
    return "\n".join(lines)


def build(session: Session, settings: Settings, since=None) -> tuple[str, str]:
    """Return ``(text, payload_hash)`` for the digest."""
    since = since or (utcnow() - timedelta(hours=24))
    new_listings = _new_listings(session, since)
    dropped, drops = _dropped(session, since)
    dead = _dead_interested(session)
    health = degraded_sources(source_health(session, settings))
    content = DigestContent(since, new_listings, dropped, drops, dead, health)
    text = _format(content, settings)
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def _last_sent(session: Session) -> DigestRun | None:
    return session.scalar(
        select(DigestRun)
        .where(DigestRun.channel == "telegram", DigestRun.status == "sent")
        .order_by(DigestRun.id.desc())
        .limit(1)
    )


def _sent_today(last: DigestRun | None, now: datetime, force: bool) -> bool:
    if force or last is None or last.sent_at is None:
        return False
    sent_at = last.sent_at
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=UTC)
    return sent_at.astimezone(now.tzinfo).date() == now.date()


def _duplicate(session: Session, payload_hash: str) -> bool:
    return (
        session.scalar(
            select(DigestRun)
            .where(
                DigestRun.channel == "telegram",
                DigestRun.status == "sent",
                DigestRun.payload_hash == payload_hash,
            )
            .limit(1)
        )
        is not None
    )


def _skip_reason(
    current, dry_run: bool, force: bool, now: datetime
) -> dict[str, object] | None:
    if not current.enabled or not current.ready:
        return {"status": "disabled", "reason": "bot desativado ou incompleto"}
    if not dry_run and not force and now.hour != current.hour:
        return {"status": "scheduled", "reason": f"aguardando {current.hour:02d}:00"}
    return None


def _send(
    row: DigestRun, current, text: str, transport, coverage_at: datetime
) -> dict[str, object]:
    try:
        telegram.send_message(current.token, current.chat_id, text, transport)
    except telegram.TelegramError as exc:
        row.status = "failed"
        row.error = str(exc)
        return {"status": "failed", "error": str(exc)}
    row.status = "sent"
    row.sent_at = coverage_at
    return {"status": "sent", "text": text}


def _lock_digest(session: Session) -> None:
    if session.get_bind().dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(_DIGEST_LOCK_KEY)))


def _skip_result(session: Session, reason: dict[str, object] | None):
    if reason is not None and reason["status"] == "disabled":
        session.add(DigestRun(channel="telegram", status="disabled", created_at=utcnow()))
    return reason


def _delivery_block(
    last: DigestRun | None, now: datetime, force: bool, dry_run: bool
) -> dict[str, object] | None:
    if dry_run or not _sent_today(last, now, force):
        return None
    return {"status": "skipped", "reason": "já enviado hoje"}


def _duplicate_block(
    session: Session, payload_hash: str, dry_run: bool
) -> dict[str, object] | None:
    if dry_run or not _duplicate(session, payload_hash):
        return None
    return {"status": "skipped", "reason": "payload já enviado"}


def run(
    settings: Settings, dry_run: bool = False, transport=None, force: bool = False
) -> dict[str, object]:
    """Build and optionally send the digest; records a ``digest_run`` row."""
    with session_scope(settings) as session:
        _lock_digest(session)
        current = telegram.effective(session, settings)
        now = datetime.now(ZoneInfo(settings.digest_timezone))
        reason = _skip_result(session, _skip_reason(current, dry_run, force, now))
        if reason is not None:
            return reason
        last = _last_sent(session)
        block = _delivery_block(last, now, force, dry_run)
        if block is not None:
            return block
        # Include writes that arrive during this build or delivery in the next run.
        coverage_at = utcnow()
        since = last.sent_at if last and last.sent_at else coverage_at - timedelta(hours=24)
        text, payload_hash = build(session, settings, since)
        block = _duplicate_block(session, payload_hash, dry_run)
        if block is not None:
            return block
        row = DigestRun(
            channel="telegram",
            status="dry-run" if dry_run else "pending",
            payload_hash=payload_hash,
            created_at=utcnow(),
        )
        session.add(row)
        session.flush()
        if dry_run:
            return {"status": "dry-run", "text": text}
        return _send(row, current, text, transport, coverage_at)
