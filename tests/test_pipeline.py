"""Pipeline tests: price/type filtering, idempotent upsert, triage preservation."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from imovel.models import Listing, ListingDetail, PriceHistory, Run, Source, Triage
from imovel.pipeline import (
    _criteria_with_overrides,
    _deactivate_missing,
    _ingest,
    _is_unique_violation,
    _should_deactivate,
    _upsert,
)
from imovel.sources.base import RawListing, Scraper, SourceConfig, SourceSpec


@pytest.fixture(autouse=True)
def _pipeline_source(settings):
    """SQLite now enforces FKs, so the fake scraper's source must exist."""
    from imovel.db import create_all, session_scope

    create_all(settings)
    with session_scope(settings) as db:
        if db.get(Source, "test") is None:
            db.add(Source(id="test", name="Test", type="json_ld", config={}, enabled=True))


class FakeScraper(Scraper):
    type_name = "fake"

    def __init__(self, listings: list[RawListing], *args, **kwargs) -> None:
        """Store the listings this fake scraper yields."""
        super().__init__(*args, **kwargs)
        self.listings = listings

    def fetch(self):
        yield from self.listings


def _raw(external_id: str = "1", price: str = "400000", **overrides) -> RawListing:
    data = {
        "external_id": external_id,
        "url": f"https://example.com/imovel/{external_id}",
        "title": "Casa no Centro",
        "property_type": "house",
        "city": "Rio Claro",
        "neighborhood": "Centro",
        "price": Decimal(price) if price is not None else None,
        "area_usable": Decimal("100"),
        "area_land": Decimal("250"),
        "bedrooms": 3,
        "photos": ["https://example.com/1.jpg"],
    }
    data.update(overrides)
    return RawListing(**data)


def _make_scraper(listings, settings, criteria) -> FakeScraper:
    spec = SourceSpec(
        id="test", name="Test", type="fake", config=SourceConfig(host="https://example.com")
    )
    return FakeScraper(listings, spec, criteria, settings, None)  # type: ignore[arg-type]


def _new_run(session, criteria) -> Run:
    run = Run(source_id="test", min_price=criteria.min_price, max_price=criteria.max_price)
    session.add(run)
    session.flush()
    return run


def test_ingest_commits_in_batches(session, criteria, settings, monkeypatch):
    """A long run commits every COMMIT_EVERY kept listings instead of only at the end."""
    criteria.max_items_per_run = 1000
    commits: list[int] = []
    monkeypatch.setattr(session, "commit", lambda: commits.append(1))
    raws = [_raw(str(i)) for i in range(201)]

    _ingest(
        session,
        _make_scraper(raws, settings, criteria),
        criteria,
        _new_run(session, criteria),
        seen_ids=set(),
    )

    assert commits == [1]


def test_ingest_marks_partial_when_item_cap_is_hit(session, criteria, settings):
    """Hitting max_items_per_run must not let the run deactivate the unseen tail."""
    criteria.max_items_per_run = 2
    scraper = _make_scraper([_raw("1"), _raw("2"), _raw("3")], settings, criteria)

    _ingest(
        session,
        scraper,
        criteria,
        _new_run(session, criteria),
        seen_ids=set(),
    )

    assert scraper.complete is False


def test_ingest_makes_relative_urls_absolute(session, criteria, settings):
    """Relative source URLs must become absolute before the image proxy/link sees them."""
    raw = _raw(
        "1",
        url="imovel/1",
        photos=["https://[invalid/foto.jpg", "/foto.jpg", "data:image/png;base64,x"],
    )

    _ingest(
        session,
        _make_scraper([raw], settings, criteria),
        criteria,
        _new_run(session, criteria),
        seen_ids=set(),
    )

    listing = session.scalar(select(Listing))
    assert listing.url == "https://example.com/imovel/1"
    assert listing.photos == ["https://example.com/foto.jpg"]
    assert listing.photo_large == "https://example.com/foto.jpg"


def test_only_complete_clean_runs_deactivate():
    """Only complete clean runs deactivate."""
    from types import SimpleNamespace

    assert _should_deactivate(SimpleNamespace(complete=True), None) is True
    assert _should_deactivate(SimpleNamespace(complete=False), None) is False
    assert _should_deactivate(None, None) is False
    assert _should_deactivate(SimpleNamespace(complete=True), RuntimeError("boom")) is False


def _seed_race_listing(session) -> None:
    """Store the row that a concurrent process inserted after the prefetch."""
    session.add(
        Listing(
            source_id="test",
            external_id="1",
            url="https://example.com/imovel/1",
            title="Casa",
            price=Decimal("400000"),
            is_active=True,
        )
    )
    session.flush()


def _assert_race_recovered(session, run) -> None:
    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    assert listing is not None
    assert listing.price == Decimal("420000")
    assert run.updated == 1
    assert run.created == 0
    assert run.kept == 1
    assert session.query(Listing).count() == 1
    assert session.query(PriceHistory).count() == 1


def test_upsert_recovers_from_a_unique_key_race(session, criteria, settings):
    """A concurrent insert between prefetch and write must fall back to an update."""
    _seed_race_listing(session)
    run = _new_run(session, criteria)

    _upsert(session, "test", _raw("1", price="420000"), run, {})

    _assert_race_recovered(session, run)


def test_upsert_recovers_from_a_unique_key_race_without_prefetch(
    session, criteria, settings, monkeypatch
):
    """The fallback SELECT can miss a row that appears before the insert."""
    _seed_race_listing(session)
    run = _new_run(session, criteria)
    real_scalar = session.scalar
    calls = {"count": 0}

    def scalar(*args, **kwargs):
        calls["count"] += 1
        return None if calls["count"] == 1 else real_scalar(*args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    _upsert(session, "test", _raw("1", price="420000"), run, None)

    assert calls["count"] == 2
    _assert_race_recovered(session, run)


def test_only_unique_violations_are_treated_as_a_race():
    """Only unique violations are treated as a race."""
    unique = IntegrityError("insert", {}, Exception("UNIQUE constraint failed: listing.url"))
    not_null = IntegrityError("insert", {}, Exception("NOT NULL constraint failed: listing.url"))

    assert _is_unique_violation(unique) is True
    assert _is_unique_violation(not_null) is False


def test_ingest_keeps_only_listings_in_window(session, criteria, settings):
    """Ingest keeps only listings in window."""
    raws = [
        _raw("1", "400000"),
        _raw("2", "90000"),  # below window
        _raw("3", "900000"),  # above window
        _raw("4", "300000", property_type="land"),  # out of scope
        _raw("5", "300000", property_type=None),  # unknown type is kept
        _raw("6", "350000", neighborhood="Jardim Claret"),
    ]
    run = _new_run(session, criteria)
    _ingest(session, _make_scraper(raws, settings, criteria), criteria, run, seen_ids=set())

    assert run.fetched == 6
    assert run.skipped_out_of_range == 2
    assert run.skipped_out_of_scope == 1
    assert run.kept == 3
    assert run.created == 3

    ids = set(session.scalars(select(Listing.external_id)).all())
    assert ids == {"1", "5", "6"}


def test_ingest_respects_neighborhood_filter(session, criteria, settings):
    """Ingest respects neighborhood filter."""
    criteria.neighborhoods = ["Centro"]
    raws = [_raw("1"), _raw("2", neighborhood="Jardim Claret")]
    run = _new_run(session, criteria)
    _ingest(session, _make_scraper(raws, settings, criteria), criteria, run, seen_ids=set())

    assert run.kept == 1
    assert run.skipped_out_of_scope == 1


def test_second_run_is_idempotent_and_preserves_triage(session, criteria, settings):
    """Second run is idempotent and preserves triage."""
    raws = [_raw("1"), _raw("2", "500000")]

    run = _new_run(session, criteria)
    _ingest(session, _make_scraper(raws, settings, criteria), criteria, run, seen_ids=set())
    assert run.created == 2

    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    triage = session.get(Triage, listing.id)
    triage.seen = True
    triage.interested = "yes"
    session.flush()

    run2 = _new_run(session, criteria)
    _ingest(session, _make_scraper(raws, settings, criteria), criteria, run2, seen_ids=set())

    assert run2.created == 0
    assert run2.updated == 2
    assert session.query(Listing).count() == 2
    assert session.get(Triage, listing.id).interested == "yes"
    # price unchanged -> no extra history rows
    assert session.query(PriceHistory).count() == 2


def test_price_change_creates_history(session, criteria, settings):
    """Price change creates history."""
    run = _new_run(session, criteria)
    _ingest(session, _make_scraper([_raw("1", "400000")], settings, criteria), criteria, run, seen_ids=set())

    run2 = _new_run(session, criteria)
    _ingest(session, _make_scraper([_raw("1", "380000")], settings, criteria), criteria, run2, seen_ids=set())

    prices = [row.price for row in session.scalars(select(PriceHistory).order_by(PriceHistory.id))]
    assert len(prices) == 2
    assert prices[-1] == Decimal("380000")


def test_deactivate_missing_marks_absent_listings(session, criteria, settings):
    """Deactivate missing marks absent listings."""
    raws = [_raw("1"), _raw("2")]
    run = _new_run(session, criteria)
    _ingest(session, _make_scraper(raws, settings, criteria), criteria, run, seen_ids=set())

    run2 = _new_run(session, criteria)
    _ingest(session, _make_scraper([_raw("1")], settings, criteria), criteria, run2, seen_ids={"1"})
    deactivated = _deactivate_missing(session, "test", {"1"})

    assert deactivated == 1
    gone = session.scalar(select(Listing).where(Listing.external_id == "2"))
    assert gone.is_active is False
    assert session.scalar(select(Listing).where(Listing.external_id == "1")).is_active is True


def test_source_row_is_not_touched_by_ingest(session, criteria, settings):
    """Source row is not touched by ingest."""
    run = _new_run(session, criteria)
    _ingest(session, _make_scraper([_raw("1")], settings, criteria), criteria, run, seen_ids=set())

    source = session.get(Source, "test")
    assert source.enabled is True
    assert source.type == "json_ld"


@pytest.mark.parametrize("price", ["100000", "600000"])
def test_window_boundaries_are_inclusive(session, criteria, settings, price):
    """Window boundaries are inclusive."""
    run = _new_run(session, criteria)
    _ingest(session, _make_scraper([_raw("1", price)], settings, criteria), criteria, run, seen_ids=set())
    assert run.kept == 1


def test_photo_large_falls_back_to_first_photo(session, criteria, settings):
    """Photo large falls back to first photo."""
    run = _new_run(session, criteria)
    _ingest(session, _make_scraper([_raw("1")], settings, criteria), criteria, run, seen_ids=set())

    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    assert listing.photo_large == "https://example.com/1.jpg"


def test_photo_large_prefers_explicit_value(session, criteria, settings):
    """Photo large prefers explicit value."""
    run = _new_run(session, criteria)
    raw = _raw("1", photo_large="https://example.com/large.jpg")
    _ingest(session, _make_scraper([raw], settings, criteria), criteria, run, seen_ids=set())

    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    assert listing.photo_large == "https://example.com/large.jpg"


def test_price_overrides_use_a_transient_criteria_copy(criteria):
    """--min-price/--max-price must not be persisted by a one-off scrape."""
    original = (criteria.min_price, criteria.max_price)

    effective = _criteria_with_overrides(criteria, 200_000, 500_000)

    assert effective is not criteria
    assert effective.min_price == Decimal("200000")
    assert effective.max_price == Decimal("500000")
    assert original == (criteria.min_price, criteria.max_price)


def test_run_source_records_a_failure_after_a_database_error(settings, monkeypatch):
    """A failed transaction must still leave a persisted failed Run row."""
    from sqlalchemy.exc import OperationalError

    import imovel.pipeline as pipeline
    from imovel.db import session_scope

    def boom(*_args, **_kwargs):
        raise OperationalError("SELECT 1", {}, Exception("boom"))

    monkeypatch.setattr(pipeline, "_ingest", boom)

    config = {"host": "https://example.com", "sale_paths": ["venda"]}
    run = pipeline.run_source(settings, ("test", "Test", "json_ld", config, True))

    assert run.status == "failed"
    assert run.finished_at is not None
    assert "OperationalError" in run.error
    with session_scope(settings) as db:
        persisted = db.get(Run, run.id)
        assert persisted.status == "failed"
        assert persisted.finished_at is not None


def test_repeated_listing_does_not_consume_the_item_budget(session, criteria, settings):
    """Repeated listing does not consume the item budget."""
    run = _new_run(session, criteria)
    duplicate = _raw("1")
    _ingest(
        session,
        _make_scraper([duplicate, duplicate], settings, criteria),
        criteria,
        run,
        seen_ids=set(),
    )

    assert run.fetched == 1
    assert run.kept == 1


def test_url_changes_are_applied_to_existing_listings(session, criteria, settings):
    """Url changes are applied to existing listings."""
    first = _make_scraper([_raw("1")], settings, criteria)
    _ingest(session, first, criteria, _new_run(session, criteria), seen_ids=set())
    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    listing.detail = ListingDetail(error="HTTP 410")
    session.flush()
    second = _make_scraper(
        [_raw("1", url="https://example.com/imovel/novo")], settings, criteria
    )
    _ingest(session, second, criteria, _new_run(session, criteria), seen_ids=set())

    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    assert listing.url == "https://example.com/imovel/novo"
    assert session.get(ListingDetail, listing.id) is None


def test_a_transient_missing_price_keeps_the_value_and_the_history(session, criteria, settings):
    """A transient missing price keeps the value and the history."""
    for price in ("400000", None, "400000"):
        scraper = _make_scraper([_raw("1", price=price)], settings, criteria)
        _ingest(
            session,
            scraper,
            criteria,
            _new_run(session, criteria),
            seen_ids=set(),
        )

    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    history = session.scalars(select(PriceHistory).where(PriceHistory.listing_id == listing.id)).all()
    assert listing.price == Decimal("400000")
    assert len(history) == 1


def test_deactivation_requires_a_clean_request_log(session, criteria, settings):
    """Deactivation requires a clean request log."""
    scraper = _make_scraper([], settings, criteria)
    assert _should_deactivate(scraper, None, 0) is True
    assert _should_deactivate(scraper, None, 1) is False
    assert _should_deactivate(scraper, RuntimeError("x"), 0) is False


def test_http_gone_listing_is_not_resurrected_by_the_catalog(session, criteria, settings):
    """Http gone listing is not resurrected by the catalog."""
    _ingest(
        session,
        _make_scraper([_raw("1")], settings, criteria),
        criteria,
        _new_run(session, criteria),
        seen_ids=set(),
    )
    listing = session.scalar(select(Listing).where(Listing.external_id == "1"))
    listing.is_active = False
    listing.deactivated_reason = "http_gone"
    session.flush()

    _ingest(
        session,
        _make_scraper([_raw("1")], settings, criteria),
        criteria,
        _new_run(session, criteria),
        seen_ids=set(),
    )
    assert listing.is_active is False
    assert listing.deactivated_reason == "http_gone"

    _ingest(
        session,
        _make_scraper([_raw("1", url="https://example.com/imovel/republicado")], settings, criteria),
        criteria,
        _new_run(session, criteria),
        seen_ids=set(),
    )
    assert listing.is_active is True
    assert listing.deactivated_reason is None
    assert listing.link_checked_at is None


@pytest.mark.parametrize("failed_flush", [True, False])
def test_failed_run_only_counts_surviving_writes(settings, monkeypatch, failed_flush):
    """Failed run only counts surviving writes."""
    import imovel.pipeline as pipeline
    from imovel.db import session_scope

    def ingest(session, _scraper, _criteria, run, _seen):
        for name in ("first", "second"):
            session.add(Listing(source_id="test", external_id=name, url=f"https://example.com/{name}"))
            run.created += 1
            run.kept += 1
            session.flush()
            if name == "first":
                session.commit()
        if failed_flush:
            session.add(Listing(source_id="test", external_id="second", url="https://example.com/dup"))
            session.flush()
        raise ValueError("parser stopped")

    monkeypatch.setattr(pipeline, "_ingest", ingest)
    config = {"host": "https://example.com", "sale_paths": ["venda"]}
    run = pipeline.run_source(settings, ("test", "Test", "json_ld", config, True))
    assert run.status == "failed"
    assert ("IntegrityError" if failed_flush else "parser stopped") in run.error
    with session_scope(settings) as session:
        assert session.query(Listing).count() == run.kept == run.created == (1 if failed_flush else 2)


def test_run_all_rejects_negative_and_inverted_price_overrides(settings):
    """run_all rejects negative prices and an effective range inverted against saved criteria."""
    import imovel.pipeline as pipeline
    from imovel.db import session_scope
    from imovel.models import Criteria

    with session_scope(settings) as db:
        db.merge(
            Criteria(
                id=1,
                min_price=Decimal("100000"),
                max_price=Decimal("600000"),
                property_types=["house", "apartment"],
                neighborhoods=[],
                max_pages_per_source=5,
                max_items_per_run=100,
            )
        )

    with pytest.raises(ValueError, match=">= 0"):
        pipeline.run_all(settings, min_price=-1)
    with pytest.raises(ValueError, match=">= 0"):
        pipeline.run_all(settings, max_price=-1)
    with pytest.raises(ValueError, match="effective"):
        pipeline.run_all(settings, max_price=50000)


def test_price_override_does_not_deactivate_missing(session, criteria, settings, monkeypatch):
    """A temporary price override must not deactivate listings outside the window."""
    import imovel.pipeline as pipeline
    from imovel.db import session_scope

    listing = Listing(
        source_id="test",
        external_id="old",
        url="https://example.com/old",
        is_active=True,
    )
    session.add(listing)
    session.flush()
    old_id = listing.id
    session.commit()

    class FreshScraper(Scraper):
        type_name = "fake"

        def fetch(self):
            yield _raw("fresh", price="250000")

    def make_scraper(_type_name: str):
        def factory(spec, crit, cfg, client):
            return FreshScraper(spec, crit, cfg, client)

        return factory

    def make_spec(*_args, **_kwargs):
        return SourceSpec(
            id="test", name="Test", type="fake", config=SourceConfig(host="https://example.com")
        )

    monkeypatch.setattr(pipeline, "get_scraper", make_scraper)
    monkeypatch.setattr(pipeline, "build_spec", make_spec)

    run = pipeline.run_source(
        settings,
        ("test", "Test", "fake", {"host": "https://example.com"}, True),
        min_price=200_000,
    )

    assert run.deactivated == 0
    with session_scope(settings) as db:
        assert db.get(Listing, old_id).is_active is True
        fresh = db.scalar(select(Listing).where(Listing.external_id == "fresh"))
        assert fresh is not None
        assert fresh.is_active is True
