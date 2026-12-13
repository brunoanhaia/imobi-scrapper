"""Daily Telegram digest built from the local database."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .db import session_scope
from .health import degraded_sources, source_health
from .insights import price_drops
from .models import DigestRun, Listing, PriceHistory, Triage, utcnow
from .notifications import telegram


def _base_url(settings: Settings) -> str:
    host = next((part.strip() for part in settings.allowed_hosts.split(",") if part.strip()), "")
    return f"https://{host}" if host else ""


def _line(listing: Listing, settings: Settings) -> str:
    price = f"R$ {Decimal(listing.price):,.0f}".replace(",", ".") if listing.price else "sem preço"
    where = listing.neighborhood or "Rio Claro"
    base = _base_url(settings)
    link = f"{base}/imovel/{listing.id}" if base else f"/imovel/{listing.id}"
    return f"- {price} · {where} · {listing.property_type or 'imóvel'} · {link}"


def build(session: Session, settings: Settings, since=None) -> tuple[str, str]:
    """Return ``(text, payload_hash)`` for the digest."""
    since = since or (utcnow() - timedelta(hours=24))
    new_listings = list(
        session.scalars(
            select(Listing)
            .where(Listing.is_active.is_(True), Listing.first_seen_at >= since)
            .order_by(Listing.first_seen_at.desc())
            .limit(15)
        )
    )
    changed_ids = list(
        session.scalars(
            select(PriceHistory.listing_id)
            .where(PriceHistory.seen_at >= since)
            .group_by(PriceHistory.listing_id)
        )
    )
    drops = price_drops(session, changed_ids)
    dropped = []
    if drops:
        dropped = list(
            session.scalars(
                select(Listing).where(Listing.id.in_(list(drops)[:15])).order_by(Listing.price.asc())
            )
        )
    interested_dead = list(
        session.scalars(
            select(Listing)
            .join(Triage, Triage.listing_id == Listing.id)
            .where(
                Triage.interested == "yes",
                Listing.is_active.is_(False),
            )
            .limit(10)
        )
    )
    health = degraded_sources(source_health(session, settings))

    lines = [f"Imóveis Rio Claro — resumo de {since:%d/%m %H:%M}", ""]
    lines.append(f"Novos imóveis: {len(new_listings)}")
    lines.extend(_line(listing, settings) for listing in new_listings)
    if dropped:
        lines.extend(["", f"Quedas de preço: {len(dropped)}"])
        for listing in dropped:
            previous, current = drops[listing.id]
            lines.append(
                f"- R$ {Decimal(previous):,.0f} → R$ {Decimal(current):,.0f} · "
                f"{listing.neighborhood or 'Rio Claro'} · /imovel/{listing.id}".replace(",", ".")
            )
    if interested_dead:
        lines.extend(["", f"Interessados fora do ar: {len(interested_dead)}"])
        lines.extend(f"- /imovel/{listing.id}" for listing in interested_dead)
    if health:
        lines.extend(["", "Fontes com problema:"])
        lines.extend(f"- {row['name']}: {row['verdict']}" for row in health)
    if len(lines) <= 3:
        lines.append("Nenhuma novidade no período.")
    text = "\n".join(lines)
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def run(
    settings: Settings, dry_run: bool = False, transport=None, force: bool = False
) -> dict[str, object]:
    """Build and optionally send the digest; records a ``digest_run`` row."""
    with session_scope(settings) as session:
        current = telegram.effective(session, settings)
        if not current.enabled or not current.ready:
            row = DigestRun(channel="telegram", status="disabled", created_at=utcnow())
            session.add(row)
            return {"status": "disabled", "reason": "bot desativado ou incompleto"}
        now = datetime.now(ZoneInfo(settings.digest_timezone))
        if not dry_run and not force and now.hour != current.hour:
            return {"status": "scheduled", "reason": f"aguardando {current.hour:02d}:00"}
        last = session.scalar(
            select(DigestRun)
            .where(DigestRun.channel == "telegram", DigestRun.status == "sent")
            .order_by(DigestRun.id.desc())
            .limit(1)
        )
        if last and last.sent_at:
            sent_at = last.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=UTC)
            if not force and sent_at.astimezone(now.tzinfo).date() == now.date():
                return {"status": "skipped", "reason": "já enviado hoje"}
        since = last.sent_at if last and last.sent_at else utcnow() - timedelta(hours=24)
        text, payload_hash = build(session, settings, since)
        duplicate = session.scalar(
            select(DigestRun)
            .where(
                DigestRun.channel == "telegram",
                DigestRun.status == "sent",
                DigestRun.payload_hash == payload_hash,
            )
            .limit(1)
        )
        if duplicate is not None:
            return {"status": "skipped", "reason": "payload já enviado"}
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
        try:
            telegram.send_message(current.token, current.chat_id, text, transport)
        except telegram.TelegramError as exc:
            row.status = "failed"
            row.error = str(exc)
            return {"status": "failed", "error": str(exc)}
        row.status = "sent"
        row.sent_at = utcnow()
        return {"status": "sent", "text": text}
