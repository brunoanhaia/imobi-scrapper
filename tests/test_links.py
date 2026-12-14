"""Link validation: dead pages deactivate listings, browser-only sources are skipped."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from imovel.db import create_all, session_scope
from imovel.http import HttpError
from imovel.links import check_links, probe_status
from imovel.models import Listing, Source


class FakeClient:
    """Minimal stand-in for HttpClient: 410 for one URL, 200 for the rest."""

    def __init__(self, dead_url: str) -> None:
        """Remember which URL should answer 410."""
        self.dead_url = dead_url
        self.calls: list[str] = []

    def get(self, url: str, **_kwargs):
        self.calls.append(url)
        if url == self.dead_url:
            raise HttpError(f"GET {url} -> HTTP 410", status=410)
        return SimpleNamespace(status_code=200)


def _listing(source_id: str, external_id: str, url: str) -> Listing:
    return Listing(
        source_id=source_id,
        external_id=external_id,
        url=url,
        title="Imóvel",
        price=300000,
        is_active=True,
        photos=[],
    )


@pytest.fixture
def db(settings):
    create_all(settings)
    with session_scope(settings) as session:
        session.add_all(
            [
                Source(id="agency", name="Agência", type="imoview_api", config={}, enabled=True),
                Source(id="portal", name="Portal", type="zap_group_html", config={}, enabled=True),
            ]
        )
        session.add_all(
            [
                _listing("agency", "1", "https://agency.example.com/imovel/1"),
                _listing("agency", "2", "https://agency.example.com/imovel/2"),
                _listing("portal", "3", "https://portal.example.com/imovel/3"),
            ]
        )
    return settings


def test_dead_link_deactivates_the_listing(db):
    client = FakeClient(dead_url="https://agency.example.com/imovel/1")

    result = check_links(db, limit=10, client=client)  # type: ignore[arg-type]

    assert result.checked == 2  # the browser-only portal is skipped
    assert result.dead == 1

    with session_scope(db) as session:
        dead = session.scalar(select(Listing).where(Listing.external_id == "1"))
        alive = session.scalar(select(Listing).where(Listing.external_id == "2"))
        skipped = session.scalar(select(Listing).where(Listing.external_id == "3"))

    assert dead.is_active is False
    assert dead.link_checked_at is not None
    assert alive.is_active is True
    assert alive.link_checked_at is not None
    assert skipped.link_checked_at is None


def test_only_the_requested_source_is_checked(db):
    client = FakeClient(dead_url="https://none.example.com/x")

    result = check_links(db, limit=10, source_id="agency", client=client)  # type: ignore[arg-type]

    assert result.checked == 2
    assert all("agency.example.com" in url for url in client.calls)


def test_transport_failure_does_not_deactivate(db):
    class BrokenClient:
        def get(self, url: str, **_kwargs):
            raise HttpError(f"GET {url} failed after 3 attempts")

    result = check_links(db, limit=10, client=BrokenClient())  # type: ignore[arg-type]

    assert result.checked == 2
    assert result.dead == 0
    assert result.failed == 2

    with session_scope(db) as session:
        assert all(listing.is_active for listing in session.scalars(select(Listing)).all())


def test_private_listing_url_is_never_fetched(db):
    """A scraped URL pointing at loopback/private space must not trigger a request."""
    with session_scope(db) as session:
        session.add(_listing("agency", "9", "http://127.0.0.1:8080/admin"))

    client = FakeClient(dead_url="https://none.example.com/x")
    result = check_links(db, limit=10, client=client)  # type: ignore[arg-type]

    assert "http://127.0.0.1:8080/admin" not in client.calls
    assert result.failed == 1
    with session_scope(db) as session:
        private = session.scalar(select(Listing).where(Listing.external_id == "9"))
    assert private.is_active is True


def test_probe_status_prefers_the_bodyless_status_method(settings):
    class StatusClient:
        def __init__(self) -> None:
            self.status_calls: list[str] = []
            self.get_calls: list[str] = []

        def status(self, url: str) -> int:
            self.status_calls.append(url)
            return 404

        def get(self, url: str):
            self.get_calls.append(url)
            return SimpleNamespace(status_code=200)

    client = StatusClient()
    assert probe_status("https://agency.example.com/imovel/1", settings, client=client) == 404
    assert client.status_calls == ["https://agency.example.com/imovel/1"]
    assert client.get_calls == []


def test_dead_link_records_http_gone(db):
    client = FakeClient(dead_url="https://agency.example.com/imovel/1")

    check_links(db, limit=10, client=client)  # type: ignore[arg-type]

    with session_scope(db) as session:
        dead = session.scalar(select(Listing).where(Listing.external_id == "1"))
    assert dead.deactivated_reason == "http_gone"


class TransientClient:
    """Every probe fails with a 503, which must not refresh the verdict."""

    def get(self, url: str, **_kwargs):
        raise HttpError(f"GET {url} -> HTTP 503", status=503)


def test_transient_error_does_not_refresh_link_checked_at(db):
    from datetime import UTC, datetime

    old = datetime(2020, 1, 1, tzinfo=UTC)
    with session_scope(db) as session:
        for listing in session.scalars(select(Listing).where(Listing.source_id == "agency")):
            listing.link_checked_at = old

    result = check_links(db, limit=10, client=TransientClient())  # type: ignore[arg-type]

    assert result.failed == 2
    with session_scope(db) as session:
        for listing in session.scalars(select(Listing).where(Listing.source_id == "agency")):
            assert listing.link_checked_at.replace(tzinfo=None) == old.replace(tzinfo=None)
            assert listing.is_active is True


def test_transient_failures_rotate_across_sweeps(db):
    """Retry later listings even when the first target always fails."""
    calls = []

    class Client(TransientClient):
        def get(self, url, **kwargs):
            calls.append(url)
            return super().get(url, **kwargs)

    for _ in range(2):
        check_links(db, limit=1, client=Client())
    assert len(set(calls)) == 2


def test_sweep_discards_success_after_another_manager_restores(db, tmp_path):
    """An old HTTP success cannot resurrect a restored inactive listing."""
    from imovel.backup import BackupManager

    db = db.model_copy(update={"state_dir": str(tmp_path), "backup_dir": str(tmp_path / "backups")})
    archive = tmp_path / "old.dump"
    with session_scope(db) as session:
        listing = session.get(Listing, 1)
        listing.is_active = False
        listing.deactivated_reason = "http_gone"
    BackupManager(db).dump(archive)
    with session_scope(db) as session:
        session.get(Listing, 1).is_active = True
    check_links(db, client=FakeClient(""), on_progress=lambda r: BackupManager(db).restore(archive)
                if r.checked == 1 else None)
    with session_scope(db) as session:
        listing = session.get(Listing, 1)
        assert not listing.is_active
        assert listing.deactivated_reason == "http_gone"


def test_sweep_session_accepts_an_explicit_sqlite_driver(tmp_path):
    """sqlite+pysqlite must use the SQLite lock path, not PostgreSQL LOCK TABLE."""
    from imovel.config import Settings
    from imovel.db import create_all
    from imovel.links import _sweep_session

    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+pysqlite:///{tmp_path / 'links.db'}",
        state_dir=str(tmp_path),
    )
    create_all(settings)
    with _sweep_session(settings) as (session, identity):
        assert session.get_bind().dialect.name == "sqlite"
        assert identity is not None
