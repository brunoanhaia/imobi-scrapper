"""Collection pipeline: load sources, run their scraper, normalize, filter, persist and audit."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError, IntegrityError, InterfaceError, OperationalError
from sqlalchemy.orm import Session

from .config import Settings
from .db import ensure_schema, session_scope
from .http import HttpClient
from .models import (
    Criteria,
    Listing,
    PriceHistory,
    Run,
    RunStatus,
    Source,
    Triage,
    utcnow,
)
from .normalize import absolute_image_url, absolute_url, build_group_key, content_hash, normal_key
from .sources import RawListing, Scraper, SourceSpec, get_scraper, load_all

logger = logging.getLogger(__name__)

MUTABLE_FIELDS = (
    "url",
    "title",
    "description",
    "purpose",
    "property_type",
    "city",
    "neighborhood",
    "address",
    "price",
    "condo_fee",
    "iptu",
    "area_usable",
    "area_land",
    "area_total",
    "bedrooms",
    "bathrooms",
    "parking",
    "advertiser",
    "photos",
)

# A long scrape commits in batches so a crash/restart loses at most this many listings.
COMMIT_EVERY = 200


def load_criteria(session: Session, settings: Settings) -> Criteria:
    criteria = session.get(Criteria, 1)
    if criteria is None:
        criteria = Criteria(
            id=1,
            min_price=settings.default_min_price,
            max_price=settings.default_max_price,
            property_types=["house", "apartment"],
            neighborhoods=[],
            max_pages_per_source=settings.max_pages_per_source,
            max_items_per_run=settings.max_items_per_run,
        )
        session.add(criteria)
        session.flush()
    return criteria


def build_spec(source_id: str, name: str, type_name: str, config: dict) -> SourceSpec:
    scraper_cls = get_scraper(type_name)
    validated = scraper_cls.config_model.model_validate(config or {})
    return SourceSpec(id=source_id, name=name, type=type_name, config=validated)


def run_all(
    settings: Settings,
    only: set[str] | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
) -> list[Run]:
    """Run every enabled source (or the ones in ``only``) and return their run rows."""
    ensure_schema(settings)
    load_all()

    _validate_price_overrides(settings, min_price, max_price)
    selected, skipped = _select_sources(_snapshot(settings), only)
    for source_id in skipped:
        logger.info("skipping source %s (disabled or not selected)", source_id)

    results: list[Run] = []
    for row in selected:
        try:
            results.append(
                run_source(settings, row, min_price=min_price, max_price=max_price)
            )
        except Exception:  # noqa: BLE001 - one broken source must not stop the others
            logger.exception("source %s crashed outside the run recorder", row[0])
    return results


def _saved_price_bounds(settings: Settings) -> tuple[Decimal, Decimal]:
    """Return the persisted criteria price range (or the deployment defaults)."""
    with session_scope(settings) as session:
        criteria = session.get(Criteria, 1)
        if criteria is None:
            return settings.default_min_price, settings.default_max_price
        return Decimal(criteria.min_price), Decimal(criteria.max_price)


def _effective_price_bounds(
    settings: Settings, min_price: int | None, max_price: int | None
) -> tuple[Decimal, Decimal]:
    """Merge CLI overrides with persisted criteria, rejecting an inverted explicit range."""
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValueError("min_price must be <= max_price")
    saved_min, saved_max = _saved_price_bounds(settings)
    effective_min = Decimal(min_price) if min_price is not None else saved_min
    effective_max = Decimal(max_price) if max_price is not None else saved_max
    return effective_min, effective_max


def _validate_price_overrides(
    settings: Settings, min_price: int | None, max_price: int | None
) -> None:
    """Reject negative overrides and an inverted effective range after merging with criteria."""
    for value, name in ((min_price, "min_price"), (max_price, "max_price")):
        if value is not None and value < 0:
            raise ValueError(f"{name} must be >= 0")
    if min_price is None and max_price is None:
        return
    effective_min, effective_max = _effective_price_bounds(settings, min_price, max_price)
    if effective_min > effective_max:
        raise ValueError("effective min_price must be <= effective max_price")


def _snapshot(settings: Settings) -> list[tuple[str, str, str, dict, bool]]:
    """Read the sources once; price overrides are applied to a transient criteria copy."""
    with session_scope(settings) as session:
        sources = session.scalars(select(Source).order_by(Source.id)).all()
        return [(s.id, s.name, s.type, dict(s.config or {}), s.enabled) for s in sources]


def _select_sources(snapshot, only: set[str] | None):
    selected = [row for row in snapshot if _is_selected(row, only)]
    skipped = [row[0] for row in snapshot if not _is_selected(row, only)]
    return selected, skipped


def _is_selected(row: tuple[str, str, str, dict, bool], only: set[str] | None) -> bool:
    return row[4] and (only is None or row[0] in only)


def _criteria_with_overrides(
    criteria: Criteria, min_price: int | None, max_price: int | None
) -> Criteria:
    """Apply one-off CLI price limits without writing them to the criteria row."""
    if min_price is None and max_price is None:
        return criteria
    return Criteria(
        id=criteria.id,
        purpose=criteria.purpose,
        min_price=Decimal(min_price) if min_price is not None else criteria.min_price,
        max_price=Decimal(max_price) if max_price is not None else criteria.max_price,
        property_types=list(criteria.property_types or []),
        neighborhoods=list(criteria.neighborhoods or []),
        max_pages_per_source=criteria.max_pages_per_source,
        max_items_per_run=criteria.max_items_per_run,
    )


@dataclass
class _RunState:
    """Mutable state shared by the run setup, ingestion and finalization helpers."""

    settings: Settings
    source_id: str
    run: Run
    criteria: Criteria
    client: HttpClient | None = None
    scraper: Scraper | None = None
    seen_ids: set[str] = dataclass_field(default_factory=set)
    error: Exception | None = None
    price_override: bool = False


def _copy_client_counters(state: _RunState) -> None:
    if state.scraper is not None:
        state.scraper.close()
        state.run.requests = state.scraper.requests
        state.run.failed_requests = state.scraper.failed_requests
    elif state.client is not None:
        state.run.requests = state.client.requests
        state.run.failed_requests = state.client.failed


def _finish_successful_run(session: Session, state: _RunState) -> None:
    run = state.run
    if not state.price_override and _should_deactivate(
        state.scraper, None, run.failed_requests
    ):
        run.deactivated = _deactivate_missing(session, state.source_id, state.seen_ids)
    if state.scraper is not None and not state.scraper.complete:
        logger.info(
            "source %s: partial enumeration, keeping unseen listings active",
            state.source_id,
        )
    run.status = _status_for(run)


def _finalize_run(session: Session, state: _RunState) -> None:
    _copy_client_counters(state)
    if state.client is not None:
        state.client.close()
    if state.error is None:
        _finish_successful_run(session, state)
    else:
        state.run.status = RunStatus.failed.value
        state.run.error = f"{type(state.error).__name__}: {state.error}"[:2000]
    state.run.finished_at = utcnow()
    session.flush()


def _new_run_state(
    session: Session,
    settings: Settings,
    source_id: str,
    min_price: int | None,
    max_price: int | None,
) -> _RunState:
    criteria = _criteria_with_overrides(
        load_criteria(session, settings), min_price, max_price
    )
    return _RunState(
        settings=settings,
        source_id=source_id,
        run=Run(
            source_id=source_id,
            started_at=utcnow(),
            min_price=criteria.min_price,
            max_price=criteria.max_price,
        ),
        criteria=criteria,
        price_override=min_price is not None or max_price is not None,
    )


def run_source(
    settings: Settings,
    row: tuple[str, str, str, dict, bool],
    min_price: int | None = None,
    max_price: int | None = None,
) -> Run:
    source_id, name, type_name, config, *_ = row
    if (Path(settings.state_dir) / "maintenance").exists():
        raise RuntimeError("database maintenance in progress; source skipped")
    logger.info("starting source %s (%s)", source_id, name)

    with session_scope(settings) as session:
        state = _new_run_state(session, settings, source_id, min_price, max_price)
        session.add(state.run)
        # Persist the audit baseline so rollback restores counters to the last committed batch.
        session.commit()
        run_id = state.run.id

        try:
            state.client = HttpClient(settings)
            state.scraper = get_scraper(type_name)(
                build_spec(source_id, name, type_name, config),
                state.criteria,
                settings,
                state.client,
            )
            _ingest(session, state.scraper, state.criteria, state.run, state.seen_ids)
        except Exception as exc:  # noqa: BLE001 - recorded in the run row
            logger.exception("source %s failed", source_id)
            state.error = exc
            if not session.is_active or isinstance(exc, DBAPIError):
                session.rollback()
                state.run = session.get_one(Run, run_id)
        finally:
            _finalize_run(session, state)

        run = state.run
        logger.info(
            "source %s: status=%s fetched=%s kept=%s created=%s updated=%s "
            "out_of_range=%s out_of_scope=%s other_city=%s invalid=%s deactivated=%s",
            source_id,
            run.status,
            run.fetched,
            run.kept,
            run.created,
            run.updated,
            run.skipped_out_of_range,
            run.skipped_out_of_scope,
            run.skipped_other_city,
            run.skipped_invalid,
            run.deactivated,
        )
        session.commit()
        session.expunge(run)
        return run


def _should_deactivate(
    scraper: Scraper | None, error: Exception | None, failed_requests: int = 0
) -> bool:
    """Only a clean, complete enumeration may mark the unseen listings as gone."""
    return (
        error is None
        and failed_requests == 0
        and scraper is not None
        and scraper.complete
    )


def _status_for(run: Run) -> str:
    if run.kept == 0:
        return RunStatus.suspect.value
    if run.failed_requests:
        return RunStatus.partial.value
    return RunStatus.ok.value


@dataclass
class _Scope:
    """The criteria reduced to what the filter needs."""

    types: set[str]
    neighborhoods: set[str]
    min_price: Decimal
    max_price: Decimal

    @classmethod
    def from_criteria(cls, criteria: Criteria) -> _Scope:
        return cls(
            types={normal_key(t) for t in (criteria.property_types or []) if t},
            neighborhoods={normal_key(n) for n in (criteria.neighborhoods or []) if n},
            min_price=Decimal(criteria.min_price),
            max_price=Decimal(criteria.max_price),
        )

    def rejection(self, raw: RawListing) -> str | None:
        """Why this listing is out of scope, or ``None`` when it should be stored."""
        if not raw.url or not raw.external_id or not raw.url.startswith(("http://", "https://")):
            return "invalid"
        if self._out_of_scope(raw):
            return "scope"
        if raw.price is not None and not (self.min_price <= raw.price <= self.max_price):
            return "range"
        return None

    def _out_of_scope(self, raw: RawListing) -> bool:
        if self.types and raw.property_type and normal_key(raw.property_type) not in self.types:
            return True
        if (
            self.neighborhoods
            and raw.neighborhood
            and normal_key(raw.neighborhood) not in self.neighborhoods
        ):
            return True
        return False


def _normalize_urls(raw: RawListing, host: str) -> RawListing:
    """Make the listing URL and photos absolute so links and the image proxy work."""
    photos = [url for photo in raw.photos if (url := absolute_image_url(host, photo))]
    photo_large = absolute_image_url(host, raw.photo_large) or (photos[0] if photos else None)
    return raw.model_copy(
        update={
            "url": absolute_url(host, raw.url) or "",
            "photos": photos,
            "photo_large": photo_large,
        }
    )


def _reject(scope: _Scope, raw: RawListing, run: Run) -> bool:
    rejection = scope.rejection(raw)
    if rejection is None:
        return False
    if rejection == "invalid":
        run.skipped_invalid += 1
    elif rejection == "scope":
        run.skipped_out_of_scope += 1
    elif rejection == "range":
        run.skipped_out_of_range += 1
    return True


def _persist_item(session: Session, scraper: Scraper, raw: RawListing, run: Run, existing) -> bool:
    counters = (run.created, run.updated, run.kept)
    try:
        # One bad row (DataError/IntegrityError) must not abort the whole source.
        with session.begin_nested():
            _upsert(session, scraper.spec.id, raw, run, existing)
    except Exception as exc:  # noqa: BLE001 - per-item isolation
        if not session.is_active or isinstance(exc, (OperationalError, InterfaceError)):
            raise
        run.created, run.updated, run.kept = counters
        run.skipped_invalid += 1
        logger.warning(
            "source %s: skipped invalid listing %s: %s",
            scraper.spec.id,
            raw.external_id,
            exc,
        )
        return False
    return True


def _ingest(
    session: Session,
    scraper: Scraper,
    criteria: Criteria,
    run: Run,
    seen_ids: set[str],
) -> None:
    scope = _Scope.from_criteria(criteria)
    host = getattr(scraper.spec.config, "host", "")
    existing = {
        listing.external_id: listing
        for listing in session.scalars(
            select(Listing).where(Listing.source_id == scraper.spec.id)
        )
    }
    for raw in scraper.fetch():
        raw = _normalize_urls(raw, host)
        if raw.external_id in seen_ids:
            continue
        if run.fetched >= criteria.max_items_per_run:
            scraper.complete = False
            logger.warning(
                "source %s reached max_items_per_run=%s, stopping",
                scraper.spec.id,
                criteria.max_items_per_run,
            )
            break
        run.fetched += 1
        seen_ids.add(raw.external_id)
        if _reject(scope, raw, run):
            continue
        if _persist_item(session, scraper, raw, run, existing):
            if run.kept and run.kept % COMMIT_EVERY == 0:
                session.commit()


def _upsert(
    session: Session,
    source_id: str,
    raw: RawListing,
    run: Run,
    existing_by_external: dict[str, Listing] | None = None,
) -> None:
    now = utcnow()
    if existing_by_external is not None:
        listing = existing_by_external.get(raw.external_id)
        if listing is not None:
            _update_listing(session, listing, raw, now, run)
            return
        listing = _insert_or_update(session, source_id, raw, now, run)
        existing_by_external[raw.external_id] = listing
        return

    existing = session.scalar(
        select(Listing).where(
            Listing.source_id == source_id, Listing.external_id == raw.external_id
        )
    )
    if existing is not None:
        _update_listing(session, existing, raw, now, run)
        return
    _insert_or_update(session, source_id, raw, now, run)


def _is_unique_violation(error: IntegrityError) -> bool:
    """Whether the failure is a unique-key conflict rather than another integrity rule."""
    orig = getattr(error, "orig", None)
    if getattr(orig, "pgcode", None) == "23505" or getattr(orig, "sqlstate", None) == "23505":
        return True
    message = str(orig or error).lower()
    return "unique constraint" in message or "duplicate key" in message


def _insert_or_update(
    session: Session, source_id: str, raw: RawListing, now, run: Run
) -> Listing:
    """Insert, or fall back to an update when another process won the unique-key race."""
    # begin_nested() flushes pending state before opening the SAVEPOINT; flush here so a
    # failure from an earlier row cannot be mistaken for this insert's conflict.
    # One SAVEPOINT per insert costs an extra round trip; revisit with dialect-specific
    # ON CONFLICT if insert throughput becomes a bottleneck.
    session.flush()
    try:
        with session.begin_nested():
            listing = _insert_listing(session, source_id, raw, now)
    except IntegrityError as error:
        if not _is_unique_violation(error):
            raise
        existing = session.scalar(
            select(Listing).where(
                Listing.source_id == source_id, Listing.external_id == raw.external_id
            )
        )
        if existing is None:
            raise
        _update_listing(session, existing, raw, now, run)
        return existing
    # Counters live outside the savepoint: a database rollback cannot undo Python state.
    run.created += 1
    run.kept += 1
    return listing


def _insert_listing(
    session: Session, source_id: str, raw: RawListing, now
) -> Listing:
    listing = Listing(
        source_id=source_id,
        external_id=raw.external_id,
        first_seen_at=now,
        last_seen_at=now,
        is_active=True,
        **{field: getattr(raw, field) for field in MUTABLE_FIELDS},
    )
    _apply_derived(listing, raw)
    session.add(listing)
    session.flush()
    session.add(Triage(listing_id=listing.id))
    if raw.price is not None:
        session.add(PriceHistory(listing_id=listing.id, price=raw.price, seen_at=now))
    return listing


def _last_history_price(session: Session, listing_id: int) -> Decimal | None:
    value = session.scalar(
        select(PriceHistory.price)
        .where(PriceHistory.listing_id == listing_id)
        .order_by(PriceHistory.seen_at.desc(), PriceHistory.id.desc())
        .limit(1)
    )
    return Decimal(value) if value is not None else None


def _update_listing(session: Session, existing: Listing, raw: RawListing, now, run: Run) -> None:
    previous_price = existing.price
    previous_url = existing.url
    for field in MUTABLE_FIELDS:
        # A portal that omits the price in one run must not erase the last known value.
        if field == "price" and raw.price is None:
            continue
        setattr(existing, field, getattr(raw, field))
    _apply_derived(existing, raw)
    existing.last_seen_at = now
    if existing.deactivated_reason == "http_gone" and raw.url == previous_url:
        # The catalog API still returns a page that answered 404/410: do not resurrect it.
        existing.is_active = False
    else:
        if raw.url != previous_url:
            existing.deactivated_reason = None
            existing.link_checked_at = None
            existing.link_attempted_at = None
            existing.detail = None
        existing.is_active = True
    if raw.price is not None:
        current = Decimal(raw.price)
        changed = previous_price is None or Decimal(previous_price) != current
        if changed and (
            previous_price is not None or _last_history_price(session, existing.id) != current
        ):
            session.add(PriceHistory(listing_id=existing.id, price=raw.price, seen_at=now))
    run.updated += 1
    run.kept += 1


def _apply_derived(listing: Listing, raw: RawListing) -> None:
    listing.content_hash = _hash(raw)
    listing.group_key = _group_key(raw)
    listing.photo_large = raw.photo_large or (raw.photos[0] if raw.photos else None)


def _hash(raw: RawListing) -> str:
    return content_hash(
        title=raw.title,
        price=str(raw.price),
        area=str(raw.area_usable),
        neighborhood=raw.neighborhood,
        bedrooms=str(raw.bedrooms),
    )


def _group_key(raw: RawListing) -> str | None:
    return build_group_key(
        neighborhood=raw.neighborhood,
        property_type=raw.property_type,
        bedrooms=raw.bedrooms,
        area=raw.area_usable or raw.area_land or raw.area_total,
        price=raw.price,
    )


def _deactivate_missing(session: Session, source_id: str, seen_ids: set[str]) -> int:
    if not seen_ids:
        return 0
    result = session.execute(
        update(Listing)
        .where(Listing.source_id == source_id, Listing.external_id.notin_(seen_ids))
        .where(Listing.is_active.is_(True))
        .values(is_active=False)
    )
    return result.rowcount or 0
