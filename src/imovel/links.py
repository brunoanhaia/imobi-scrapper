"""Batch validation of listing URLs."""
# Imoview-backed agencies keep listing properties in their API after removing the page, so
# the page itself is the source of truth. This sweep checks a bounded number of links per run
# and deactivates the ones that return 404/410, using ``link_attempted_at`` to rotate the sample.
# Only sources that answer plain HTTP are checked; the browser-only portals would just return
# 403 and waste requests.

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url

from .backup import fcntl
from .config import Settings
from .db import session_scope
from .http import HttpClient, HttpError
from .models import Listing, Source, utcnow
from .netguard import OutboundURLRejected, validate_outbound_url

logger = logging.getLogger(__name__)

DEAD_STATUS = {404, 410}
PLAIN_HTTP_TYPES = {"json_ld", "imoview_api", "kenlo_api", "generic_html"}


DEFAULT_TTL = timedelta(hours=12)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def link_is_fresh(listing, ttl: timedelta = DEFAULT_TTL) -> bool:
    """True while ``listing.link_checked_at`` is recent enough to trust."""
    return (
        listing.link_checked_at is not None
        and utcnow() - _aware(listing.link_checked_at) < ttl
    )


def probe_status(url: str, settings: Settings, client=None, *, nonblocking: bool = False) -> int | None:
    """Return the HTTP status for ``url``; ``None`` when the transport itself failed.

    Listing URLs come from scraped markup, so they are treated as untrusted: private,
    loopback and reserved addresses are never contacted (SSRF guard).
    """
    try:
        validate_outbound_url(url)
    except OutboundURLRejected:
        # Do not log the URL: listing URLs are untrusted and may carry credentials/tokens.
        logger.info("skipping link check for a non-public URL")
        return None

    own_client = client is None
    if client is None:
        # Re-check redirects too: a public URL may redirect to loopback/private space.
        client = HttpClient(settings, validate_outbound=True)

    try:
        if nonblocking:
            probe_fn = getattr(client, "probe", None)
            if probe_fn is not None:
                return probe_fn(url)
        status_fn = getattr(client, "status", None)
        if status_fn is not None:
            return status_fn(url)
        return client.get(url).status_code
    except HttpError as exc:
        return exc.status
    except Exception:  # noqa: BLE001 - never hide a listing because of a transport error
        return None
    finally:
        if own_client:
            client.close()


def _conclusive(status: int | None) -> bool:
    """Only a definitive answer rotates the link-check queue."""
    return status is not None and (200 <= status < 400 or status in DEAD_STATUS)


def apply_probe(session, listing, status: int | None) -> bool:
    """Store a probe result; 404/410 deactivate the listing. Returns ``listing.is_active``."""
    if status in DEAD_STATUS:
        listing.is_active = False
        listing.deactivated_reason = "http_gone"
        listing.link_checked_at = utcnow()
    elif status is not None and 200 <= status < 400:
        listing.is_active = True
        listing.deactivated_reason = None
        listing.link_checked_at = utcnow()
    # ``None``/5xx/429 are transient: keep the old state and retry on the next sweep.
    session.flush()
    return listing.is_active


def validate_listing(session, settings: Settings, listing, client=None, ttl=DEFAULT_TTL) -> bool:
    """True when the listing page answers; 404/410 deactivate it."""
    # Results are cached in ``listing.link_checked_at`` so a page view does not hit the agency
    # every time. Transport failures are treated as "still alive" (do not hide a property
    # because the network blinked).
    if link_is_fresh(listing, ttl):
        return listing.is_active
    return apply_probe(session, listing, probe_status(listing.url, settings, client))


@dataclass
class LinkCheckResult:
    checked: int = 0
    dead: int = 0
    failed: int = 0

    def summary(self) -> str:
        return f"checked={self.checked} dead={self.dead} failed={self.failed}"


@contextmanager
def _sweep_session(settings: Settings):
    """Pin the database identity through commit, never across network calls."""
    if make_url(settings.database_url).get_backend_name() == "sqlite":
        # SQLite restores replace the file under BackupManager's exclusive lock.
        lock = Path(settings.state_dir) / "backup.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a+") as handle:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_SH)
            with session_scope(settings) as session:
                database = session.get_bind().url.database
                yield session, Path(database).stat().st_ino if database != ":memory:" else None
    else:
        with session_scope(settings) as session:
            # Both restore paths recreate public.listing. Hold its relation lock so a
            # concurrent DROP cannot race the identity check and the subsequent writes.
            session.execute(text("LOCK TABLE public.listing IN ACCESS SHARE MODE"))
            yield session, session.scalar(text("SELECT 'public.listing'::regclass::oid"))


def _targets(settings: Settings, limit: int, source_id: str | None):
    with _sweep_session(settings) as (session, identity):
        statement = (
            select(Listing.id, Listing.url)
            .join(Source, Source.id == Listing.source_id)
            .where(Listing.is_active.is_(True), Source.type.in_(PLAIN_HTTP_TYPES))
            .order_by(
                func.coalesce(Listing.link_attempted_at, Listing.link_checked_at).asc().nulls_first(),
                Listing.first_seen_at.desc(), Listing.id.desc(),
            )
            .limit(limit)
        )
        if source_id:
            statement = statement.where(Listing.source_id == source_id)
        return identity, [(row[0], row[1]) for row in session.execute(statement).all()]


def check_links(
    settings: Settings,
    limit: int = 30,
    source_id: str | None = None,
    client: HttpClient | None = None,
    on_progress: Callable[[LinkCheckResult], None] | None = None,
) -> LinkCheckResult:
    if (Path(settings.state_dir) / "maintenance").exists():
        logger.info("database maintenance in progress; skipping link checks")
        return LinkCheckResult()
    identity, targets = _targets(settings, limit, source_id)
    result = LinkCheckResult()
    own_client = client is None
    # Reuse one keep-alive pool, but keep the SSRF guard on every redirect hop.
    client = client or HttpClient(settings, validate_outbound=True)
    statuses: list[tuple[int, str, int | None]] = []

    try:
        for listing_id, url in targets:
            result.checked += 1
            status = probe_status(url, settings, client=client)
            _tally(result, status)
            statuses.append((listing_id, url, status))
            # Do not lose the whole sweep if the process stops after a batch of probes.
            if len(statuses) >= 25:
                _store_statuses(settings, statuses, identity)
                statuses.clear()
            if on_progress is not None:
                on_progress(result)
    finally:
        if own_client:
            client.close()

    # One transaction for the whole sweep, after all the network calls.
    _store_statuses(settings, statuses, identity)
    return result


def _tally(result: LinkCheckResult, status: int | None) -> None:
    if status in DEAD_STATUS:
        result.dead += 1
    elif status is None or status >= 500:
        result.failed += 1


def _store_statuses(settings: Settings, statuses: list[tuple[int, str, int | None]], identity) -> None:
    """Persist the check timestamps and deactivate the listings whose page is gone."""
    if not statuses:
        return
    with _sweep_session(settings) as (session, current):
        if current != identity:
            return
        for listing_id, tested_url, status in statuses:
            listing = session.get(Listing, listing_id)
            if listing is None or listing.url != tested_url:
                continue
            listing.link_attempted_at = utcnow()
            if status in DEAD_STATUS:
                listing.is_active = False
                listing.deactivated_reason = "http_gone"
                listing.link_checked_at = utcnow()
            elif _conclusive(status):
                listing.is_active = True
                listing.deactivated_reason = None
                listing.link_checked_at = utcnow()
