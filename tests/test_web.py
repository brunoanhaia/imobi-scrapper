"""Web interface tests: SPA shell, JSON API, auth, triage, detail, backup and security."""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import subprocess  # nosec B404 - fixed local Node test harness
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from imovel import __version__
from imovel.app_settings import app_login_required, ensure_app_settings
from imovel.config import Settings
from imovel.db import ensure_schema, session_scope
from imovel.detail import ListingDetail
from imovel.limits import STRING_LIMITS
from imovel.models import AppSetting, Listing, Source, Triage, TriageEvent
from imovel.models import ListingDetail as ListingDetailRow
from imovel.querying import Filters
from imovel.server import create_app
from imovel.sources.base import RawListing
from imovel.web.queries import fetch_deck

ADMIN_USER = "admin"
ADMIN_PASSWORD = secrets.token_urlsafe(18)
SESSION_SECRET = secrets.token_urlsafe(16)
OTHER_SECRET = secrets.token_urlsafe(16)


class _BodyEndRecorder:
    """Pure ASGI middleware that records when the final response-body message is sent."""

    def __init__(self, app, events: list[str]) -> None:
        self.app = app
        self.events = events

    async def __call__(self, scope, receive, send) -> None:
        async def send_with_marker(message) -> None:
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                self.events.append("body-end")

        await self.app(scope, receive, send_with_marker)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'web.db'}",
        rate_limit_seconds=0.0,
        admin_secret_key=SESSION_SECRET,
        backup_dir=str(tmp_path / "backups"),
        state_dir=str(tmp_path),
    )


@pytest.fixture(autouse=True)
def _no_external_validation(monkeypatch):
    """The deck checks the top link in a background task; tests must never hit the network."""
    monkeypatch.setattr("imovel.api.listings.probe_status", lambda *args, **kwargs: 200)


@pytest.fixture
def client(settings, monkeypatch):
    def fake_detail(url: str, _settings, **_kwargs) -> ListingDetail:
        return ListingDetail(
            title="Detalhe",
            description="Descrição completa do imóvel.",
            photos=["https://cdn.chavesnamao.com.br/a.jpg", "https://cdn.chavesnamao.com.br/b.jpg"],
            condo_fee=Decimal("450"),
            iptu=Decimal("120"),
            area_land=Decimal("250"),
        )

    monkeypatch.setattr("imovel.api.detail.fetch_detail", fake_detail)

    app = create_app(settings, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    events: list[str] = []
    app.add_middleware(_BodyEndRecorder, events=events)
    with TestClient(app) as test_client:
        test_client.body_events = events
        with session_scope(settings) as session:
            session.add(Source(id="agency", name="Agência", type="json_ld", config={}, enabled=True))
            session.add(Source(id="portal", name="Portal", type="json_ld", config={}, enabled=True))
            session.add(
                Listing(
                    source_id="agency",
                    external_id="1",
                    url="https://example.com/imovel/1",
                    title="Casa no Centro",
                    property_type="house",
                    neighborhood="Centro",
                    price=Decimal("450000"),
                    area_usable=Decimal("150"),
                    area_land=Decimal("250"),
                    bedrooms=3,
                    bathrooms=2,
                    parking=1,
                    photos=["https://cdn.chavesnamao.com.br/1.jpg"],
                    photo_large="https://cdn.chavesnamao.com.br/1-large.jpg",
                    group_key="grupo-1",
                    is_active=True,
                )
            )
            session.add(
                Listing(
                    source_id="portal",
                    external_id="2",
                    url="https://example.com/imovel/2",
                    title="Apartamento no Claret",
                    property_type="apartment",
                    neighborhood="Jardim Claret",
                    price=Decimal("320000"),
                    area_usable=Decimal("80"),
                    bedrooms=2,
                    photos=["https://cdn.chavesnamao.com.br/2.jpg"],
                    photo_large="https://cdn.chavesnamao.com.br/2-large.jpg",
                    group_key="grupo-1",
                    is_active=True,
                )
            )
        yield test_client


def _login(client: TestClient) -> str:
    client.headers["X-CSRF-Token"] = _csrf(client)
    response = client.post("/api/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert response.status_code == 200
    csrf = response.json()["csrf"]
    client.headers["X-CSRF-Token"] = csrf
    return csrf


def _csrf(client: TestClient) -> str:
    response = client.get("/api/session")
    assert response.status_code == 200
    return response.json()["csrf"]


def _admin_csrf(client: TestClient) -> None:
    """Fetch the admin login page, which sets the double-submit cookie and meta token."""
    response = client.get("/admin/login")
    match = re.search(r'name="admin-csrf-token" content="([^"]+)"', response.text)
    assert match is not None
    client.headers["X-CSRF-Token"] = match.group(1)


def _cards(client: TestClient, mode: str = "novos", **params):
    query = {"mode": mode, **params}
    response = client.get("/api/listings", params=query)
    assert response.status_code == 200
    return response.json()


def _card_ids(client: TestClient, mode: str = "novos", **params) -> list[int]:
    return [card["id"] for card in _cards(client, mode, **params)["cards"]]


def _triage(client: TestClient, listing_id: int = 1, decision: str = "yes"):
    return client.post(f"/api/listings/{listing_id}/triage", json={"decision": decision})


def _preview(client: TestClient, decision: str = "no", q: str = ""):
    response = client.post("/api/bulk/preview", json={"decision": decision, "q": q})
    assert response.status_code == 200
    return response.json()


def test_admin_can_disable_app_login_while_admin_areas_stay_protected(client, settings):
    """Disabling app login opens triage only; admin APIs and sqladmin stay protected."""
    session = client.get("/api/session").json()
    assert session["require_login"] is True
    assert session["login_required"] is True
    assert client.get("/api/listings").status_code == 401

    with session_scope(settings) as db:
        row = db.get(AppSetting, 1)
        assert row is not None
        assert row.require_login is True
        row.require_login = False

    session = client.get("/api/session").json()
    assert session["authenticated"] is False
    assert session["require_login"] is False
    assert session["login_required"] is False

    assert client.get("/api/listings").status_code == 200
    image = client.get("/img", params={"u": "http://insecure.example.com/a.jpg"})
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/svg+xml")
    for path in ("/api/status", "/api/backup", "/api/settings/telegram"):
        assert client.get(path).status_code == 401

    client.headers["X-CSRF-Token"] = session["csrf"]
    triage = client.post("/api/listings/1/triage", json={"decision": "yes"})
    assert triage.status_code == 200
    epoch = client.app.state.session_epoch.current()
    assert client.post("/api/logout", json={}).status_code == 401
    assert client.app.state.session_epoch.current() == epoch

    admin = client.get("/admin/", follow_redirects=False)
    assert admin.status_code in {302, 303, 307}
    assert "/admin/login" in admin.headers["location"]

    with session_scope(settings) as db:
        db.get(AppSetting, 1).require_login = True
    assert client.get("/api/listings").status_code == 401


def test_admin_settings_view_is_available(client):
    """The admin back office exposes the app login setting."""
    _admin_csrf(client)
    login = client.post(
        "/admin/login",
        data={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        follow_redirects=False,
    )
    assert login.status_code == 302
    page = client.get("/admin/app-setting/edit/1")
    assert page.status_code == 200
    assert "Exigir login no app" in page.text


def test_app_login_defaults_to_required(settings):
    """A fresh settings row keeps login required unless the admin disables it."""
    ensure_schema(settings)
    ensure_app_settings(settings)
    assert app_login_required(settings) is True


def test_requires_login(client):
    """The API requires an authenticated session; the SPA shell is public."""
    assert client.get("/api/listings").status_code == 401
    assert client.get("/api/deck").status_code == 401
    assert client.get("/api/session").json()["authenticated"] is False
    for path in ("/", "/novos", "/deck", "/imovel/1", "/status", "/backup", "/login"):
        response = client.get(path)
        assert response.status_code == 200
        assert '<div id="root">' in response.text


def test_login_rejects_wrong_password(client):
    """Login rejects wrong password."""
    client.headers["X-CSRF-Token"] = _csrf(client)
    response = client.post("/api/login", json={"username": "admin", "password": "wrong-password"})  # nosec B105
    assert response.status_code == 401


def test_login_accepts_admin_credentials(client):
    """Login accepts admin credentials."""
    _login(client)
    session = client.get("/api/session").json()
    assert session["authenticated"] is True
    assert client.get("/api/listings").status_code == 200


def test_login_is_rate_limited(client):
    """Too many failures lock the IP even for the right password."""
    client.headers["X-CSRF-Token"] = _csrf(client)
    for _ in range(5):
        response = client.post("/api/login", json={"username": "admin", "password": "wrong-password"})  # nosec B105
        assert response.status_code == 401

    response = client.post("/api/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert response.status_code == 429


def test_logout_is_post_only(client):
    """Logout only accepts POST and then requires a new login."""
    _login(client)
    assert client.get("/api/logout").status_code == 405
    response = client.post("/api/logout", json={})
    assert response.status_code == 200
    assert client.get("/api/session").json()["authenticated"] is False
    assert client.get("/api/listings").status_code == 401


def test_readyz_checks_the_database(client):
    """Readiness succeeds when the database answers."""
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_readyz_reports_unavailable_when_the_database_fails(client, monkeypatch):
    """Readiness returns 503 when the database cannot be queried."""
    import imovel.server as server

    class BrokenScope:
        def __init__(self, _settings) -> None:
            self.settings = _settings

        def __enter__(self):
            raise RuntimeError("database is down")

        def __exit__(self, *_exc) -> bool:
            return False

    monkeypatch.setattr(server, "session_scope", BrokenScope)
    response = client.get("/readyz")
    assert response.status_code == 503


def test_version_endpoint(client):
    """The explicit version endpoint exposes the packaged version."""
    response = client.get("/version")
    assert response.status_code == 200
    assert response.json()["version"] == __version__


def test_session_exposes_version(client):
    """The SPA bootstrap payload carries the packaged version."""
    payload = client.get("/api/session").json()
    assert payload["version"] == __version__
    assert payload["login_required"] is True


def test_list_shows_cards_with_price_and_neighborhood(client):
    """List payload contains cards with price, neighborhood and sources count."""
    _login(client)
    payload = _cards(client)
    ids = {card["id"] for card in payload["cards"]}
    assert ids == {1, 2}
    by_id = {card["id"]: card for card in payload["cards"]}
    assert float(by_id[1]["price"]) == 450000
    assert by_id[1]["neighborhood"] == "Centro"
    assert by_id[1]["sources_count"] == 2  # same group_key on two sources
    assert payload["total"] == 2


def test_filters_apply(client):
    """Filters apply."""
    _login(client)
    payload = _cards(client, preco_max="400000")
    assert [card["id"] for card in payload["cards"]] == [2]
    assert payload["filters"]["max_price"] == "400000"
    assert payload["query"] == "preco_max=400000"


def test_filter_options_are_cached(client, monkeypatch):
    """The filter options are computed once per short TTL, not on every request."""
    _login(client)

    import imovel.web.queries as queries

    calls: list[int] = []
    real = queries._load_filter_options

    def counted(session):
        calls.append(1)
        return real(session)

    monkeypatch.setattr(queries, "_load_filter_options", counted)
    _cards(client)
    _cards(client)

    assert calls == [1]


def test_triage_stores_classified_at_and_undo_clears_it(client):
    """Triaging records the classification time; undo clears it."""
    _login(client)

    assert _triage(client, 1, "no").status_code == 200
    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row is not None
        assert row.classified_at is not None

    assert client.post("/api/listings/1/undo", json={}).status_code == 200
    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row is not None
        assert row.classified_at is None


def test_triage_returns_the_updated_card(client):
    """The triage endpoint returns the updated card payload for the UI."""
    _login(client)

    response = _triage(client, 1, "no")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["listing_id"] == 1
    assert payload["label"] == "Não"
    assert payload["interested"] == "no"
    assert payload["card"]["id"] == 1
    assert payload["card"]["interested"] == "no"
    assert payload["card"]["seen"] is True
    assert payload["triage"] == client.get("/api/listings/1").json()["triage"]
    assert payload["triage"]["classified_at"].endswith("+00:00")


def test_detail_triage_updates_the_buttons_state(client):
    """Triage works from the detail page and reports the new decision."""
    _login(client)

    response = _triage(client, 1, "no")

    assert response.status_code == 200
    assert response.json()["interested"] == "no"


def test_detail_shows_inserted_and_classified_times(client):
    """The detail payload exposes when the listing was inserted and classified."""
    _login(client)
    _triage(client, 1, "yes")

    payload = client.get("/api/listings/1").json()

    assert payload["listing"]["first_seen_at"]
    assert payload["triage"]["classified_at"]


def test_bulk_preview_counts_scoped_listings(client):
    """The preview counts only unseen listings matching the filters."""
    _login(client)

    preview = _preview(client, "no", "bairro=Centro")

    assert preview["count"] == 1
    assert preview["decision"] == "no"
    assert preview["decision_label"] == "Remover"
    assert preview["too_many"] is False
    assert preview["token"]


def test_bulk_apply_marks_only_matching_unseen(client):
    """Bulk apply updates the filtered unseen listings only."""
    _login(client)
    preview = _preview(client, "no", "bairro=Centro")

    response = client.post(
        "/api/bulk/apply",
        json={"q": "bairro=Centro", "decision": "no", "token": preview["token"]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["applied"] == 1
    assert payload["decision_label"] == "Remover"
    assert payload["batch_id"]
    with session_scope(client.app.state.settings) as session:
        centro = session.get(Triage, 1)
        claret = session.get(Triage, 2)
        assert centro is not None
        assert centro.seen
        assert centro.interested == "no"
        assert centro.classified_at is not None
        if claret is not None:
            assert not claret.seen


def test_bulk_only_affects_unseen(client):
    """A listing already triaged is not overwritten by a bulk action."""
    _login(client)
    _triage(client, 1, "yes")

    preview = _preview(client, "no")
    response = client.post("/api/bulk/apply", json={"decision": "no", "q": "", "token": preview["token"]})
    assert response.status_code == 200

    with session_scope(client.app.state.settings) as session:
        first = session.get(Triage, 1)
        second = session.get(Triage, 2)
        assert first is not None
        assert first.interested == "yes"
        assert second is not None
        assert second.interested == "no"


def test_bulk_rejects_unknown_decision(client):
    """Only yes/no/maybe are accepted by the bulk endpoint."""
    _login(client)

    response = client.post("/api/bulk/apply", json={"decision": "talvez", "q": ""})
    assert response.status_code == 400
    assert client.post("/api/bulk/preview", json={"decision": "talvez"}).status_code == 400


def test_bulk_action_labels(client):
    """The preview labels match the decision."""
    _login(client)
    assert _preview(client, "yes")["decision_label"] == "Aprovar"
    assert _preview(client, "maybe")["decision_label"] == "Marcar como talvez"


def test_bulk_undo_reverts_the_batch(client):
    """Bulk undo reverts the batch when no later event exists."""
    _login(client)
    preview = _preview(client, "no")
    applied = client.post(
        "/api/bulk/apply", json={"decision": "no", "q": "", "token": preview["token"]}
    ).json()

    response = client.post(f"/api/bulk/{applied['batch_id']}/undo", json={})

    assert response.status_code == 200
    assert response.json()["reverted"] == 2
    assert sorted(_card_ids(client)) == [1, 2]


def test_triage_yes_moves_listing_to_interessados(client):
    """Triage yes moves listing to interessados."""
    _login(client)

    response = _triage(client, 1, "yes")
    assert response.status_code == 200
    assert response.json()["label"] == "Interessa"

    assert 1 not in _card_ids(client, "novos")
    assert 1 in _card_ids(client, "yes")


def test_triage_maybe_goes_to_talvez(client):
    """Triage maybe goes to talvez."""
    _login(client)
    _triage(client, 1, "maybe")
    assert 1 in _card_ids(client, "maybe")
    assert 1 not in _card_ids(client, "yes")


def test_undo_restores_listing_to_novos(client):
    """Undo restores listing to novos."""
    _login(client)
    _triage(client, 1, "yes")
    assert 1 not in _card_ids(client, "novos")

    response = client.post("/api/listings/1/undo", json={})
    assert response.status_code == 200
    card = response.json()["card"]
    assert card["id"] == 1
    assert card["seen"] is False
    assert card["interested"] is None
    assert card["is_active"] is True
    assert 1 in _card_ids(client, "novos")


def test_undo_returns_the_restored_interested_flag(client):
    """Undo restores the previous decision, not an empty state."""
    _login(client)
    _triage(client, 1, "yes")
    _triage(client, 1, "no")

    restored = client.post("/api/listings/1/undo", json={})

    assert restored.status_code == 200
    payload = restored.json()
    assert payload["interested"] == "yes"
    assert payload["card"]["interested"] == "yes"
    assert payload["card"]["seen"] is True


def test_login_does_not_leak_session_data(client):
    """An unauthenticated bootstrap payload exposes no protected data."""
    payload = client.get("/api/session").json()
    assert payload["authenticated"] is False
    assert payload["login_required"] is True
    assert "csrf" in payload


def test_triage_rejects_unknown_decision(client):
    """Triage rejects unknown decision."""
    _login(client)
    assert _triage(client, 1, "banana").status_code == 400


def test_triage_unknown_listing(client):
    """Triage unknown listing."""
    _login(client)
    assert _triage(client, 999, "yes").status_code == 404


def test_detail_renders_instantly_without_touching_the_portal(client, monkeypatch):
    """Detail returns local data instantly without touching the portal."""

    def boom(*_args, **_kwargs):
        raise AssertionError("the main detail endpoint must not wait for the external fetch")

    _login(client)
    monkeypatch.setattr("imovel.api.detail.fetch_detail", boom)
    response = client.get("/api/listings/1")

    assert response.status_code == 200
    payload = response.json()
    assert payload["enriched"] is False
    assert payload["listing"]["url"] == "https://example.com/imovel/1"
    assert payload["listing"]["price"] == "450000.00"
    assert payload["detail"] is None
    assert payload["description"] == ""
    assert payload["listing"]["photos"]


def test_detail_extra_enriches_the_page(client):
    """Detail extra enriches the payload with remote data and the group."""
    _login(client)
    payload = client.get("/api/listings/1/extra").json()
    assert payload["enriched"] is True
    assert payload["description"] == "Descrição completa do imóvel."
    assert float(payload["detail"]["condo_fee"]) == 450
    assert float(payload["detail"]["area_land"]) == 250
    assert payload["photos"] == [
        "https://cdn.chavesnamao.com.br/a.jpg",
        "https://cdn.chavesnamao.com.br/b.jpg",
    ]
    assert [other["id"] for other in payload["group"]] == [2]


def test_image_proxy_falls_back_to_placeholder(client):
    """Image proxy falls back to placeholder without caching it in the browser."""
    _login(client)
    response = client.get("/img", params={"u": "http://insecure.example.com/a.jpg"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.headers["cache-control"] == "no-store"


def test_image_proxy_requires_authentication(client):
    """The image proxy is not an open endpoint."""
    response = client.get("/img", params={"u": "http://insecure.example.com/a.jpg"})
    assert response.status_code == 403


def test_deck_renders_one_card_per_group(client):
    """Deck renders one card per group."""
    _login(client)
    payload = client.get("/api/deck").json()
    assert len(payload["cards"]) == 1  # the two listings share a group
    assert payload["total"] == 1  # the SQL count sees one group
    assert payload["mode"] == "deck"


def test_novos_counter_matches_the_rendered_cards(client):
    """The list counts every row; the deck still counts unique groups."""
    _login(client)
    listing = _cards(client)
    deck = client.get("/api/deck").json()

    assert listing["total"] == 2  # two listings, even in one group
    assert deck["total"] == 1


def test_deck_total_counts_ungrouped_listings_separately(client, settings):
    """Ungrouped listings must each count as their own deck group."""
    _login(client)
    with session_scope(settings) as session:
        session.add(
            Listing(
                source_id="agency",
                external_id="3",
                url="https://example.com/imovel/3",
                title="Sem grupo",
                is_active=True,
            )
        )
    payload = client.get("/api/deck").json()
    assert payload["total"] == 2  # one group plus one ungrouped listing


def test_partial_cards_skip_count_and_filter_options(client, monkeypatch):
    """Infinite scroll requests only cards: no COUNT, filter options or saved filters."""
    _login(client)

    import imovel.web.queries as queries

    def boom(*_args, **_kwargs):
        raise AssertionError("the partial page must not run this query")

    monkeypatch.setattr("imovel.web.queries.filter_options", boom)
    monkeypatch.setattr(queries, "_count_rows", boom)

    response = client.get("/api/listings", params={"mode": "novos", "partial": "1"})
    assert response.status_code == 200
    payload = response.json()
    assert [card["id"] for card in payload["cards"]]
    assert payload["total"] == 0
    assert payload["options"] == {"neighborhoods": [], "sources": []}
    assert payload["saved_filters"] == []


def test_maintenance_flag_file_blocks_pages(client):
    """A second worker (or a restart) must see the flag file written by the restore."""
    _login(client)
    flag = client.app.state.backup.flag
    flag.write_text("restore", encoding="utf-8")
    try:
        assert client.get("/novos").status_code == 503
        assert client.get("/api/listings").status_code == 503
        assert client.get("/healthz").status_code == 200
    finally:
        flag.unlink(missing_ok=True)
    assert client.get("/novos").status_code == 200
    assert client.get("/api/listings").status_code == 200


def test_deck_uses_the_large_photo(client):
    """Deck uses the large photo."""
    _login(client)
    payload = client.get("/api/deck").json()
    photo = payload["cards"][0]["photo_large_url"]
    assert photo is not None
    assert "2-large.jpg" in photo
    assert "w=1200" in photo


def test_triage_returns_labels_without_redirects(client):
    """The API never redirects to a client-supplied next target."""
    _login(client)
    response = client.post(
        "/api/listings/1/triage",
        json={"decision": "yes", "next": "https://evil.example.com/"},
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert "location" not in response.headers


def test_deck_keeps_the_card_after_a_failed_triage(client):
    """A failed triage (unknown listing) leaves the deck untouched."""
    _login(client)
    response = _triage(client, 999, "yes")
    assert response.status_code == 404
    assert [card["id"] for card in client.get("/api/deck").json()["cards"]] == [2]


def test_deck_api_requires_auth_before_exposing_urls(client):
    """The raw external listing URL is only exposed to authenticated callers."""
    assert "example.com" not in client.get("/api/deck").text
    _login(client)
    payload = client.get("/api/deck").json()
    assert payload["cards"][0]["url"].startswith("https://")


def test_gone_listing_is_deactivated_and_flagged(client, monkeypatch):
    """Gone listing is deactivated and flagged."""
    _login(client)
    from imovel.detail import DetailFetchError

    def gone(url: str, _settings, **_kwargs):
        raise DetailFetchError(f"HTTP 410 for {url}", status=410)

    monkeypatch.setattr("imovel.api.detail.fetch_detail", gone)

    payload = client.get("/api/listings/2/extra").json()
    assert payload["gone"] is True
    assert payload["listing"]["is_active"] is False

    with session_scope(client.app.state.settings) as session:
        listing = session.scalar(select(Listing).where(Listing.external_id == "2"))
        assert listing.is_active is False


@pytest.mark.parametrize("suffix", ["", "/extra"])
def test_cached_gone_error_deactivates_without_refetch(client, monkeypatch, suffix):
    """A listing_detail row with a cached 410 must not keep the listing alive."""
    _login(client)

    with session_scope(client.app.state.settings) as session:
        session.add(ListingDetailRow(listing_id=2, photos=[], error="HTTP 410 for x"))

    def boom(*_args, **_kwargs):
        pytest.fail("should not fetch again inside the retry window")

    monkeypatch.setattr("imovel.api.detail.fetch_detail", boom)
    response = client.get(f"/api/listings/2{suffix}")

    assert response.status_code == 200
    assert response.json()["gone"] is True
    with session_scope(client.app.state.settings) as session:
        assert session.get(Listing, 2).is_active is False


def test_deck_renders_before_the_link_check_and_drops_a_dead_page(client, monkeypatch):
    """A 410 must not block the render; it disappears from the next deck load."""
    _login(client)
    events: list[str] = client.body_events
    events.clear()

    def fake_probe(url, _settings, client=None, **_kwargs):
        assert client is not None
        events.append(f"probe:{url}")
        return 410 if url.endswith("/imovel/2") else 200

    monkeypatch.setattr("imovel.api.listings.probe_status", fake_probe)

    first = client.get("/api/deck").json()
    assert 2 in [card["id"] for card in first["cards"]]
    # Message ordering: the probe starts only after the final body message was delivered.
    assert events == ["body-end", "probe:https://example.com/imovel/2"]

    second = client.get("/api/deck").json()
    assert 2 not in [card["id"] for card in second["cards"]]


def test_link_check_discards_a_result_when_the_listing_identity_changed(client, monkeypatch, settings):
    """A restore can reuse the id for another listing; the old URL's result must not apply."""
    import imovel.web as web

    def fake_probe(url, _settings, **_kwargs):
        with session_scope(settings) as session:
            session.get(Listing, 2).url = "https://example.com/imovel/replacement"
        return 410

    monkeypatch.setattr("imovel.api.listings.probe_status", fake_probe)
    _login(client)
    web._revalidate_off_request(settings, 2, client.app.state.backup)

    with session_scope(settings) as session:
        listing = session.get(Listing, 2)
        assert listing.is_active is True
        assert listing.link_checked_at is None


def test_link_check_discards_a_result_after_a_restore_boundary(client, monkeypatch, settings, tmp_path):
    """A probe that started before a restore must not write into the restored database."""
    import imovel.web as web

    backup = client.app.state.backup
    archive = tmp_path / "original.dump"
    backup.dump(archive)
    restored = False

    def fake_probe(url, _settings, **_kwargs):
        nonlocal restored
        backup.restore(archive)
        restored = True
        return 410

    monkeypatch.setattr("imovel.api.listings.probe_status", fake_probe)
    web._revalidate_off_request(settings, 2, backup)

    assert restored
    with session_scope(settings) as session:
        listing = session.get(Listing, 2)
        assert listing.is_active is True
        assert listing.link_checked_at is None


def test_link_revalidation_locks_only_the_listing_table():
    """Postgres rejects FOR UPDATE on the nullable side of the triage outer join."""
    from sqlalchemy.dialects import postgresql

    import imovel.web as web

    sql = str(web._listing_lock(1).compile(dialect=postgresql.dialect()))
    assert "LEFT OUTER JOIN triage" not in sql
    assert "FOR UPDATE OF listing" in sql


def test_deck_still_renders_when_the_check_fails(client, monkeypatch):
    """Transport errors must never hide a property."""
    _login(client)
    monkeypatch.setattr("imovel.api.listings.probe_status", lambda *a, **k: None)

    response = client.get("/api/deck")
    assert response.status_code == 200
    assert response.json()["cards"]


def test_undo_appends_an_event_instead_of_deleting(client):
    """Undo keeps the audit trail by appending an event."""
    _login(client)
    _triage(client, 1, "no")
    client.post("/api/listings/1/undo", json={})

    with session_scope(client.app.state.settings) as session:
        events = list(
            session.scalars(select(TriageEvent).where(TriageEvent.listing_id == 1).order_by(TriageEvent.id))
        )
    assert [event.decision for event in events] == ["no", "undo_stack"]


def test_undo_returns_listing_to_the_deck(client):
    """Undo brings the listing back to the unseen deck."""
    _login(client)
    _triage(client, 1, "yes")
    client.post("/api/listings/1/undo", json={})

    assert _cards(client)["total"] == 2


def _csv_header(text: str) -> list[str]:
    return text.lstrip("\ufeff").splitlines()[0].split(";")


def test_export_csv_contains_every_field_and_the_url(client):
    """Export csv contains every field and the url."""
    _login(client)
    response = client.get("/export.csv")

    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    header = _csv_header(response.text)
    assert header[0] == "id"
    assert "url" in header
    assert "photos" in header
    assert "interested" in header
    assert "classified_at" in header
    assert "price_previous" in header
    assert len(header) == len(set(header))
    assert len(header) >= 30


def test_export_csv_has_rows_and_a_real_url(client):
    """Export csv has rows and a real url."""
    _login(client)
    lines = client.get("/export.csv").text.lstrip("\ufeff").splitlines()

    assert len(lines) >= 3  # header + two listings
    assert "https://example.com/imovel/1" in "\n".join(lines)


def test_export_csv_respects_filters_and_scope(client):
    """Export csv respects filters and scope."""
    _login(client)
    _triage(client, 1, "yes")

    novos = client.get("/export.csv?scope=novos").text
    assert "example.com/imovel/1" not in novos
    assert "example.com/imovel/2" in novos

    interessados = client.get("/export.csv?scope=yes").text
    assert "example.com/imovel/1" in interessados
    assert "example.com/imovel/2" not in interessados


def test_export_json_has_number_types_and_all_keys(client):
    """Export json has number types and all keys."""
    _login(client)
    payload = client.get("/export.json").json()

    assert isinstance(payload, list)
    assert len(payload) >= 2
    first = payload[0]
    assert first["url"].startswith("https://")
    assert isinstance(first["price"], float)
    assert "interested" in first
    assert "seen" in first
    assert "photos" in first


def test_export_requires_login(client):
    """Export requires login."""
    assert client.get("/export.csv").status_code == 401
    assert client.get("/export.json").status_code == 401


@pytest.mark.parametrize("path", ["/export.csv", "/export.json"])
def test_export_browser_navigation_recovers_login(client, path):
    """Browser downloads recover via login while API clients still get 401."""
    response = client.get(path, headers={"Sec-Fetch-Mode": "navigate"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


@pytest.mark.parametrize(("route", "field"), [("login", "username"), ("setup", "token")])
def test_invalid_utf8_credentials(client, route, field):
    """Reject unpaired surrogates before processing credentials."""
    response = client.post(
        f"/api/{route}",
        content='{"' + field + r'":"\ud800"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400


def test_partial_image_clear(client, monkeypatch):
    """Report remaining markers even if some were removed."""
    _login(client)
    proxy = client.app.state.image_proxy
    monkeypatch.setattr(proxy, "clear_misses", lambda: 1)
    monkeypatch.setattr(proxy, "stats", lambda: {"misses": 1})
    assert client.post("/api/images/clear-misses", json={}).json()["ok"] is False


def test_admin_export_includes_triage(client):
    """The back-office CSV must carry the decision too, not only listing columns."""
    _login(client)
    response = client.get("/admin/listing/export/csv")

    assert response.status_code == 200
    body = response.text.lstrip("\ufeff")
    header = body.splitlines()[0].split(";")
    assert "url" in header
    assert "interested" in header
    assert "seen" in header
    assert "notes" in header


# --------------------------------------------------------------------------- backup


def test_backup_page_requires_login(client):
    """Backup API requires login; the SPA shell is public."""
    response = client.get("/api/backup")
    assert response.status_code == 401


def test_backup_download_returns_a_sqlite_dump(client):
    """Backup download returns a sqlite dump."""
    _login(client)
    response = client.post("/api/backup/download")
    assert response.status_code == 200
    assert response.content.startswith(b"SQLite format 3\x00")
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"


def test_backup_download_rejects_a_missing_csrf(client):
    """Backup download rejects a missing csrf."""
    _login(client)
    token = client.headers.pop("X-CSRF-Token")
    response = client.post("/api/backup/download")
    assert response.status_code == 400
    client.headers["X-CSRF-Token"] = token


def test_restore_roundtrip_restores_the_previous_state(client, settings):
    """Restore roundtrip restores the previous state."""
    _login(client)
    dump = client.post("/api/backup/download").content

    with session_scope(settings) as session:
        session.add(
            Listing(
                source_id="agency",
                external_id="after-dump",
                url="https://example.com/imovel/after",
                title="Anúncio criado depois do dump",
                is_active=True,
            )
        )
    with session_scope(settings) as session:
        assert session.scalar(select(Listing).where(Listing.external_id == "after-dump")) is not None

    response = client.post(
        "/api/backup/restore",
        data={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": ("backup.dump", dump, "application/octet-stream")},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True

    with session_scope(settings) as session:
        assert session.scalar(select(Listing).where(Listing.external_id == "after-dump")) is None
    safety = client.app.state.backup.safety_dumps()
    assert len(safety) == 1
    assert safety[0]["name"].startswith("pre-restore-")
    download = client.get(f"/api/backup/safety/{safety[0]['name']}")
    assert download.status_code == 200
    assert download.content.startswith(b"SQLite format 3\x00")


def test_restore_rejects_writes_from_the_previous_database_epoch(client):
    """A restore rotates the database epoch while keeping the restoring tab signed in."""
    _login(client)
    before = client.get("/api/session").json()["database_epoch"]
    dump = client.post("/api/backup/download").content
    restored = client.post(
        "/api/backup/restore",
        data={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": ("backup.dump", dump, "application/octet-stream")},
    )
    assert restored.status_code == 200
    session = client.get("/api/session").json()
    assert session["authenticated"] is True
    assert session["database_epoch"] != before

    stale_header = client.post(
        "/api/listings/1/triage",
        json={"decision": "yes"},
        headers={"X-Database-Epoch": before},
    )
    assert stale_header.status_code == 409
    stale_body = client.post(
        "/api/listings/1/triage",
        json={"decision": "yes", "database_epoch": before},
    )
    assert stale_body.status_code == 409
    assert client.get("/api/listings/1").json()["triage"]["interested"] is None

    accepted = client.post(
        "/api/listings/1/triage",
        json={"decision": "yes"},
        headers={"X-Database-Epoch": session["database_epoch"]},
    )
    assert accepted.status_code == 200


def test_restore_rejects_a_wrong_password(client):
    """Restore rejects a wrong password."""
    _login(client)
    response = client.post(
        "/api/backup/restore",
        data={"password": "nope", "confirmation": "RESTAURAR"},  # nosec B105
        files={"file": ("backup.dump", b"not a dump", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "Senha do admin" in response.json()["detail"]


def test_restore_rejects_an_invalid_archive(client):
    """Restore rejects an invalid archive."""
    _login(client)
    response = client.post(
        "/api/backup/restore",
        data={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": ("backup.dump", b"not a dump", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "inválido" in response.json()["detail"]


def test_restore_reports_missing_columns_in_an_unversioned_archive(client, tmp_path):
    """Restore reports missing columns in an unversioned archive."""
    archive = tmp_path / "legacy.dump"
    with closing(sqlite3.connect(archive)) as connection:
        connection.execute("CREATE TABLE listing (id INTEGER PRIMARY KEY, source_id VARCHAR(64))")

    _login(client)
    response = client.post(
        "/api/backup/restore",
        data={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": (archive.name, archive.read_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "backup com schema antigo" in detail
    assert "faltam colunas: listing.external_id" in detail


def test_restore_requires_the_confirmation_word(client):
    """Restore requires the confirmation word."""
    _login(client)
    response = client.post(
        "/api/backup/restore",
        data={"password": ADMIN_PASSWORD, "confirmation": "sim"},
        files={"file": ("backup.dump", b"whatever", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "RESTAURAR" in response.json()["detail"]


def test_maintenance_blocks_the_triage_pages(client):
    """Maintenance blocks the triage pages."""
    _login(client)
    client.app.state.backup.maintenance.set()
    try:
        assert client.get("/novos").status_code == 503
        assert client.get("/api/listings").status_code == 503
        assert client.get("/backup").status_code == 200
    finally:
        client.app.state.backup.maintenance.clear()


def test_backup_can_be_disabled(settings, monkeypatch):
    """Backup can be disabled."""
    monkeypatch.setattr("imovel.api.detail.fetch_detail", lambda *args, **kwargs: None)
    disabled = settings.model_copy(update={"backup_enabled": False})
    app = create_app(disabled, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app) as client:
        _login(client)
        assert client.get("/api/backup").status_code == 404
        assert client.get("/api/session").json()["backup_enabled"] is False


def test_allowed_hosts_rejects_unknown_domains(settings):
    """Allowed hosts rejects unknown domains."""
    restricted = settings.model_copy(update={"allowed_hosts": "imoveis.example.com"})
    app = create_app(restricted, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app) as client:
        assert client.get("/login", headers={"host": "imoveis.example.com"}).status_code == 200
        assert client.get("/login", headers={"host": "evil.example"}).status_code == 400


def test_triage_requires_a_csrf_token(client):
    """A logged-in write without the session token is rejected."""
    client.headers["X-CSRF-Token"] = _csrf(client)
    client.post("/api/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    client.headers.pop("X-CSRF-Token", None)
    response = _triage(client, 1, "yes")
    assert response.status_code == 400


def test_triage_rejects_a_wrong_csrf_token(client):
    """Triage rejects a wrong csrf token."""
    _login(client)
    client.headers["X-CSRF-Token"] = "wrong"
    assert _triage(client, 1, "yes").status_code == 400


def test_login_rejects_non_ascii_credentials_without_crashing(client):
    """Login rejects non ascii credentials without crashing."""
    client.headers["X-CSRF-Token"] = _csrf(client)
    response = client.post("/api/login", json={"username": "usuário", "password": "x"})  # nosec B105
    assert response.status_code == 401


def test_admin_login_uses_the_shared_limiter(client):
    """Admin login uses the shared limiter."""
    _admin_csrf(client)
    for _ in range(5):
        response = client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong"},  # nosec B105
        )
        assert response.status_code == 400
    assert (
        client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong"},  # nosec B105
        ).status_code
        == 429
    )


def test_baseline_security_headers_are_sent(client):
    """Baseline security headers are sent."""
    response = client.get("/login")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


def test_security_headers_skip_the_admin_csp_but_keep_the_rest(client):
    """Security headers skip the admin csp but keep the rest."""
    response = client.get("/admin/login")
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_detail_payload_uses_safe_urls(client):
    """Detail payload never exposes javascript: links as external URLs."""
    _login(client)
    payload = client.get("/api/listings/1").json()
    assert "javascript:" not in payload["listing"]["url"]


def test_invalid_page_number_is_tolerated(client):
    """Invalid page number is tolerated."""
    _login(client)
    response = client.get("/api/listings", params={"mode": "novos", "page": "abc"})
    assert response.status_code == 200
    assert response.json()["page"] == 1


def test_image_proxy_sets_nosniff_and_bounds_the_width(client):
    """Image proxy sets nosniff and bounds the width."""
    _login(client)
    response = client.get("/img", params={"u": "http://insecure.example.com/a.jpg"})
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert response.headers["cache-control"] == "no-store"

    assert client.get("/img", params={"u": "https://x.example/a.jpg", "w": 0}).status_code == 422
    assert client.get("/img", params={"u": "https://x.example/a.jpg", "w": 99999}).status_code == 422


def test_restore_rejects_a_non_ascii_password_without_crashing(client):
    """Restore rejects a non ascii password without crashing."""
    _login(client)
    response = client.post(
        "/api/backup/restore",
        data={"password": "senhã", "confirmation": "RESTAURAR"},  # nosec B105
        files={"file": ("backup.dump", b"not a dump", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "Senha do admin" in response.json()["detail"]


def test_cross_site_origin_is_rejected(client):
    """Cross site origin is rejected."""
    response = client.post(
        "/api/login",
        json={"username": "admin", "password": ADMIN_PASSWORD},
        headers={"origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_cross_site_fetch_metadata_is_rejected(client):
    """Cross site fetch metadata is rejected."""
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},
        headers={"sec-fetch-site": "cross-site"},
    )
    assert response.status_code == 403


def test_same_origin_post_is_allowed(client):
    """Same origin post is allowed."""
    client.headers["X-CSRF-Token"] = _csrf(client)
    response = client.post(
        "/api/login",
        json={"username": "admin", "password": ADMIN_PASSWORD},
        headers={"origin": "http://testserver"},
    )
    assert response.status_code == 200


def test_safe_next_rejects_tricky_targets():
    """Safe next rejects tricky targets."""
    from imovel.web import _safe_next

    assert _safe_next("/novos") == "/novos"
    assert _safe_next("/novos?preco_min=100") == "/novos?preco_min=100"
    bad_targets = (
        "",
        "//evil.example",
        "/\\evil.example",
        "https://evil.example",
        "javascript:alert(1)",
        "/\nX",
    )
    for bad in bad_targets:
        assert _safe_next(bad) == ""


def test_exports_are_not_stored_by_shared_caches(client):
    """Exports are not stored by shared caches."""
    _login(client)
    response = client.get("/export.csv")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/export.json").headers["cache-control"] == "no-store"


def test_openapi_is_disabled_for_a_public_host(settings):
    """Openapi is disabled for a public host."""
    public = settings.model_copy(
        update={
            "allowed_hosts": "imoveis.example.com",
            "admin_secret_key": SESSION_SECRET,
        }
    )
    app = create_app(public, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app) as local_client:
        response = local_client.get("/openapi.json", headers={"host": "imoveis.example.com"})
    assert response.status_code == 404


def test_https_sessions_use_the_host_cookie_prefix(settings):
    """Https sessions use the host cookie prefix."""
    secure = settings.model_copy(update={"session_https_only": True})
    app = create_app(secure, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app, base_url="https://testserver") as secure_client:
        secure_client.headers["X-CSRF-Token"] = secure_client.get("/api/session").json()["csrf"]
        response = secure_client.post(
            "/api/login",
            json={"username": "admin", "password": ADMIN_PASSWORD},
        )
    cookies = response.headers.get_list("set-cookie")
    assert any(cookie.startswith("__Host-session=") for cookie in cookies)
    assert all("secure" in cookie.lower() for cookie in cookies)


def test_unsafe_listing_urls_are_never_exposed_as_links(client, settings):
    """A legacy/admin-entered javascript: URL must not become a clickable target."""
    with session_scope(settings) as session:
        row = Listing(
            source_id="agency",
            external_id="unsafe-url",
            url="javascript:alert(1)",
            title="Unsafe",
            price=Decimal("300000"),
            is_active=True,
            photos=[],
        )
        session.add(row)
        session.flush()
        listing_id = row.id

    _login(client)
    detail = client.get(f"/api/listings/{listing_id}").json()
    deck = client.get("/api/deck").json()

    assert detail["listing"]["url"] == ""
    assert "javascript:" not in str(detail)
    assert "javascript:" not in str(deck)
    assert all(not str(card["url"]).startswith("javascript:") for card in deck["cards"])


def test_a_cookie_signed_with_another_key_is_rejected(client):
    """A cookie signed with another key is rejected."""
    import json
    from base64 import b64encode

    from itsdangerous import TimestampSigner

    data = b64encode(json.dumps({"authenticated": True}).encode())
    forged = TimestampSigner(OTHER_SECRET).sign(data).decode()
    response = client.get("/api/listings", headers={"cookie": f"session={forged}"})
    assert response.status_code == 401


def test_host_prefixed_session_is_shared_by_web_and_admin(settings):
    """Host prefixed session is shared by web and admin."""
    secure = settings.model_copy(update={"session_https_only": True})
    app = create_app(secure, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app, base_url="https://testserver") as secure_client:
        _admin_csrf(secure_client)
        response = secure_client.post(
            "/admin/login",
            data={"username": "admin", "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert secure_client.get("/admin/").status_code == 200
        assert secure_client.get("/api/session").json()["authenticated"] is True


def test_null_origin_from_a_same_origin_form_is_allowed(client):
    """Chromium sends Origin: null with some referrer policies; Fetch Metadata disambiguates."""
    client.headers["X-CSRF-Token"] = _csrf(client)
    response = client.post(
        "/api/login",
        json={"username": "admin", "password": ADMIN_PASSWORD},
        headers={"origin": "null", "sec-fetch-site": "same-origin"},
    )
    assert response.status_code == 200


def test_null_origin_without_fetch_metadata_is_rejected(client):
    """Null origin without fetch metadata is rejected."""
    response = client.post(
        "/api/login",
        json={"username": "admin", "password": ADMIN_PASSWORD},
        headers={"origin": "null"},
    )
    assert response.status_code == 403


def test_bulk_apply_refuses_above_the_cap(client, monkeypatch):
    """Bulk apply refuses above the cap."""
    monkeypatch.setattr("imovel.api.triage.MAX_BULK", 1)
    _login(client)
    response = client.post(
        "/api/bulk/apply", json={"decision": "no", "q": "", "token": secrets.token_hex(8)}
    )
    assert response.status_code == 400
    assert "refine os filtros" in response.json()["detail"]


def test_oversized_form_is_rejected(client):
    """Oversized form is rejected."""
    response = client.post(
        "/api/login",
        content=b"x" * (128 * 1024 + 1),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413


def test_admin_login_requires_a_csrf_token(client):
    """Admin login requires a csrf token."""
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 403


def test_admin_login_rejects_a_wrong_csrf_token(client):
    """Admin login rejects a wrong csrf token."""
    _admin_csrf(client)
    client.headers["X-CSRF-Token"] = "wrong"
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 403


def test_admin_page_injects_the_csrf_token(client):
    """Admin page injects the csrf token."""
    response = client.get("/admin/login")
    assert 'name="admin-csrf-token"' in response.text
    assert any("admin_csrf=" in cookie for cookie in response.headers.get_list("set-cookie"))


def test_admin_login_uses_the_app_login_layout(client):
    """Admin login matches the SPA login card and labels."""
    response = client.get("/admin/login")
    assert response.status_code == 200
    assert "Acesso administrativo" in response.text
    assert "Usuário" in response.text
    assert "Entrar" in response.text
    assert "tabler.min.css" not in response.text


def test_oversized_chunked_form_is_rejected(client):
    """Oversized chunked form is rejected."""

    def chunks():
        for _ in range(130):
            yield b"x" * 1024

    response = client.post(
        "/api/login",
        content=chunks(),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413


def _forged_session(value: dict) -> str:
    import json
    from base64 import b64encode

    from itsdangerous import TimestampSigner

    data = b64encode(json.dumps(value).encode())
    return TimestampSigner(SESSION_SECRET).sign(data).decode()


def test_logout_invalidates_a_copied_cookie(client):
    """Rotating the epoch on logout revokes signed cookies held by another client."""
    _login(client)
    old_epoch = client.app.state.session_epoch.current()
    client.post("/api/logout", json={})

    client.headers["cookie"] = "session=" + _forged_session(
        {
            "authenticated": True,
            "epoch": old_epoch,
            "last_seen": time.time(),
        }
    )
    response = client.get("/api/listings")
    assert response.status_code == 401


def test_an_idle_session_is_rejected(client):
    """An idle session is rejected."""
    epoch = client.app.state.session_epoch.current()
    client.headers["cookie"] = "session=" + _forged_session(
        {
            "authenticated": True,
            "epoch": epoch,
            "last_seen": time.time() - 13 * 3600,
        }
    )
    response = client.get("/api/listings")
    assert response.status_code == 401


def test_admin_logout_requires_the_csrf_token(client):
    """Admin logout requires the csrf token."""
    _admin_csrf(client)
    token = client.cookies.get("admin_csrf")
    assert token

    assert client.get("/admin/logout", follow_redirects=False).status_code == 403
    response = client.get(f"/admin/logout?csrf={token}", follow_redirects=False)
    assert response.status_code == 302


def test_admin_rejects_a_copied_cookie_after_logout(client):
    """The nested sqladmin session middleware must not resurrect a revoked cookie."""
    _admin_csrf(client)
    login = client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},
        follow_redirects=False,
    )
    assert login.status_code == 302
    copied = client.cookies.get("session")
    assert copied

    token = client.cookies.get("admin_csrf")
    assert client.get(f"/admin/logout?csrf={token}", follow_redirects=False).status_code == 302

    client.headers["cookie"] = f"session={copied}"
    response = client.get("/admin/", follow_redirects=False)
    assert response.status_code == 302


def test_a_session_past_the_absolute_lifetime_is_rejected(client):
    """A session past the absolute lifetime is rejected."""
    epoch = client.app.state.session_epoch.current()
    now = time.time()
    client.headers["cookie"] = "session=" + _forged_session(
        {
            "authenticated": True,
            "epoch": epoch,
            "issued_at": now - 8 * 24 * 3600,
            "last_seen": now,
        }
    )
    response = client.get("/api/listings")
    assert response.status_code == 401


def test_a_legacy_cookie_without_an_epoch_is_rejected(client):
    """A legacy cookie without an epoch is rejected."""
    client.headers["cookie"] = "session=" + _forged_session({"authenticated": True})
    response = client.get("/api/listings")
    assert response.status_code == 401


def test_admin_login_failure_injects_the_csrf_token(client):
    """Admin login failure injects the csrf token."""
    _admin_csrf(client)
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": "wrong"},  # nosec B105
    )
    assert response.status_code == 400
    assert 'name="admin-csrf-token"' in response.text


def test_admin_multipart_csrf_is_accepted_from_the_query_string(client):
    """Admin multipart csrf is accepted from the query string."""
    _admin_csrf(client)
    client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},
        follow_redirects=False,
    )
    token = client.cookies.get("admin_csrf")
    assert token
    client.headers.pop("X-CSRF-Token", None)

    rejected = client.post(
        "/admin/listing/create",
        files={"note": (None, "x")},
    )
    assert rejected.status_code == 403

    accepted = client.post(
        f"/admin/listing/create?csrf={token}",
        files={"note": (None, "x")},
    )
    assert accepted.status_code != 403


def test_image_proxy_revokes_a_copied_cookie_after_logout(client):
    """Image proxy revokes a copied cookie after logout."""
    _login(client)
    copied = client.cookies.get("session")
    assert copied
    client.post("/api/logout", json={})

    client.headers["cookie"] = f"session={copied}"
    response = client.get(
        "/img",
        params={"u": "http://insecure.example.com/a.jpg"},
        follow_redirects=False,
    )
    assert response.status_code == 403


def test_bulk_preview_refuses_above_the_cap(client, monkeypatch):
    """Bulk preview refuses above the cap."""
    monkeypatch.setattr("imovel.api.triage.MAX_BULK", 1)
    _login(client)
    response = client.post("/api/bulk/preview", json={"decision": "no", "q": ""})
    assert response.status_code == 200
    payload = response.json()
    assert payload["too_many"] is True
    assert "refine os filtros" in payload["error"]


@pytest.mark.parametrize(
    "query",
    [
        "page=999999999999999999999999",
        "page=9223372036854775808",
        "page=%C2%B2",
        "quartos=%C2%B2",
        "quartos=9223372036854775808",
        "quartos=999999999999999999999999",
        "preco_min=sNaN",
        "preco_min=NaN",
        "preco_min=Infinity",
        "preco_min=1e1000000000",
        "ppm2_max=sNaN",
        "ppm2_max=1e1000000000",
    ],
)
def test_hostile_query_parameters_do_not_500(client, query):
    """Huge/non-finite filters are clamped instead of reaching the database driver."""
    _login(client)
    for path in (
        f"/api/listings?mode=novos&{query}",
        f"/api/deck?{query}",
        f"/export.csv?{query}",
        f"/export.json?{query}",
    ):
        assert client.get(path).status_code == 200


def test_long_external_ids_are_hashed_instead_of_raising():
    """One oversized id must not abort the source; it maps to a stable short identity."""
    prefix = "a" * 120
    long_id = prefix + "-1"
    for model in (RawListing, Listing):
        assert model(external_id=prefix, url="https://example.com/1").external_id == prefix
        hashed = model(external_id=long_id, url="https://example.com/1").external_id
        assert hashed.startswith("sha256:")
        assert len(hashed) == 47
        assert hashed == model(external_id=long_id, url="https://example.com/1").external_id


def test_bedroom_minimum_remains_active_in_export_and_links(client, settings):
    """Bedroom minimum remains active in the listing API and exports."""
    _login(client)
    with session_scope(settings) as session:
        session.get(Listing, 1).bedrooms = 100

    for threshold in (4, 21, 100, 101, 9223372036854775808):
        payload = _cards(client, quartos=str(threshold))
        ids = {card["id"] for card in payload["cards"]}
        assert (1 in ids) == (threshold <= 100)
        expected = min(threshold, 101)
        assert payload["filters"]["bedrooms"] == expected
        export = client.get(f"/export.json?quartos={threshold}")
        assert export.status_code == 200
        assert ("Casa no Centro" in export.text) == (threshold <= 100)
        assert "Apartamento no Claret" not in export.text


def test_list_stops_requesting_more_pages_at_the_limit(client, monkeypatch):
    """List stops requesting more pages at the limit."""
    _login(client)
    monkeypatch.setattr("imovel.api.listings.MAX_PAGE", 2)
    requested_pages: list[int] = []

    def fake_fetch_cards(_session, _filters, *, mode, page, sort, with_total, settings=None, **kwargs):
        requested_pages.append(page)
        return [], True, 0

    monkeypatch.setattr("imovel.api.listings.fetch_cards", fake_fetch_cards)
    for page, expected_has_next in ((1, True), (2, False), (3, False)):
        response = client.get("/api/listings", params={"mode": "novos", "page": page})
        assert response.status_code == 200
        payload = response.json()
        assert payload["has_next"] is expected_has_next
        assert payload["next_cursor"] is None
    assert requested_pages == [1, 2, 2]


def test_next_cursor_keeps_the_active_sort(client, monkeypatch):
    """Changing sort and scrolling must not fall back to the default order."""
    _login(client)
    seen_sorts: list[str] = []

    def fake_fetch_cards(_session, _filters, *, mode, page, sort, with_total, settings=None, **kwargs):
        seen_sorts.append(sort)
        return [], True, 0

    monkeypatch.setattr("imovel.api.listings.fetch_cards", fake_fetch_cards)
    response = client.get("/api/listings", params={"mode": "novos", "sort": "price"})
    assert response.status_code == 200
    assert response.json()["sort"] == "price"
    assert seen_sorts == ["price"]


def test_filter_payload_keeps_the_active_sort(client):
    """The listing API echoes the active sort so the React form can keep it."""
    _login(client)
    payload = _cards(client, sort="ppm2")
    assert payload["sort"] == "ppm2"


def test_descartados_honours_the_sort_parameter(client):
    """Descartados honours the sort parameter."""
    _login(client)
    payload = _cards(client, "no", sort="price")
    assert payload["sort"] == "price"


def test_price_order_has_an_id_tie_breaker():
    """Price order has an id tie breaker."""
    from sqlalchemy.dialects import postgresql

    from imovel.web.queries import _order

    sql = str(_order(select(Listing), "price").compile(dialect=postgresql.dialect()))

    assert "ORDER BY listing.price ASC NULLS LAST, listing.id DESC" in sql


def test_restore_password_is_rate_limited(client):
    """Restore password is rate limited."""
    _login(client)
    for _ in range(5):
        response = client.post(
            "/api/backup/restore",
            data={"password": "nope", "confirmation": "RESTAURAR"},  # nosec B105
            files={"file": ("backup.dump", b"x", "application/octet-stream")},
        )
        assert response.status_code == 400

    response = client.post(
        "/api/backup/restore",
        data={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": ("backup.dump", b"x", "application/octet-stream")},
    )
    assert response.status_code == 429


def test_restore_reports_backup_busy_as_conflict(client, monkeypatch):
    """Restore reports backup busy as conflict."""
    from imovel.backup import BackupBusy

    _login(client)

    def busy(_self, _path):
        raise BackupBusy("em andamento")

    monkeypatch.setattr("imovel.backup.BackupManager.restore", busy)
    response = client.post(
        "/api/backup/restore",
        data={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": ("backup.dump", b"SQLite format 3\x00", "application/octet-stream")},
    )

    assert response.status_code == 409


def test_undo_restores_the_previous_decision(client):
    """Undo restores the previous decision."""
    _login(client)
    _triage(client, 1, "yes")
    _triage(client, 1, "no")

    restored = client.post("/api/listings/1/undo", json={})
    assert restored.status_code == 200
    assert restored.json()["card"]["id"] == 1
    assert restored.json()["interested"] == "yes"

    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row.seen is True
        assert row.interested == "yes"


def test_deck_skips_many_duplicates_of_one_group(client):
    """Deck skips many duplicates of one group."""
    newest = datetime.now(UTC) + timedelta(days=2)
    with session_scope(client.app.state.settings) as session:
        for index in range(20):
            session.add(
                Listing(
                    source_id="agency",
                    external_id=f"dup-{index}",
                    url=f"https://example.com/imovel/dup-{index}",
                    title="Duplicado",
                    first_seen_at=newest,
                    group_key="same-group",
                    is_active=True,
                )
            )
        session.add(
            Listing(
                source_id="agency",
                external_id="other",
                url="https://example.com/imovel/other",
                title="Outro",
                first_seen_at=newest - timedelta(days=1),
                group_key="other-group",
                is_active=True,
            )
        )
    with session_scope(client.app.state.settings) as session:
        cards, _total = fetch_deck(session, Filters(), limit=2)

    assert [card["title"] for card in cards] == ["Duplicado", "Outro"]


def test_inactive_favourite_stays_visible(client, settings):
    """Inactive favourite stays visible."""
    _login(client)
    with session_scope(settings) as session:
        listing = session.get(Listing, 1)
        listing.is_active = False
        row = session.get(Triage, 1) or Triage(listing_id=1)
        row.seen = True
        row.interested = "yes"
        session.add(row)

    payload = _cards(client, "yes")
    cards = {card["id"]: card for card in payload["cards"]}

    assert 1 in cards
    assert cards[1]["is_active"] is False


def test_detail_shows_the_local_description_immediately(client, settings):
    """Detail shows the local description immediately."""
    _login(client)
    with session_scope(settings) as session:
        session.get(Listing, 1).description = "Descrição local disponível"

    payload = client.get("/api/listings/1").json()

    assert payload["description"] == "Descrição local disponível"


def test_session_payload_does_not_expose_authenticated_chrome(client):
    """Unauthenticated sessions get login_required and no auth flag."""
    payload = client.get("/api/session").json()
    assert payload["authenticated"] is False
    assert payload["login_required"] is True


def test_spa_routes_and_assets_are_served(client):
    """The SPA shell and its hashed assets are served without exposing data."""
    _login(client)
    index = client.get("/novos")
    assert index.status_code == 200
    match = re.search(r'src="(/assets/[^"]+\.js)"', index.text)
    assert match is not None
    asset = client.get(match.group(1))
    assert asset.status_code == 200
    assert "javascript" in asset.headers["content-type"]


def test_maintenance_guard_allows_login_and_keeps_readyz_json(client):
    """Maintenance guard allows login and keeps readyz json."""
    client.app.state.backup.maintenance.set()

    assert client.get("/login").status_code == 200
    assert client.post("/api/login", json={}).status_code == 503
    ready = client.get("/readyz")
    assert ready.status_code == 503
    assert ready.json()["reason"].startswith("backup")
    assert client.get("/novos").status_code == 503


def test_deck_payload_has_the_expected_actions(client):
    """Deck cards expose the fields the action buttons and links need."""
    _login(client)
    card = client.get("/api/deck").json()["cards"][0]
    for key in ("id", "price", "neighborhood", "photo_large_url", "interested"):
        assert key in card


def test_deck_cards_use_stacked_styles_and_allow_vertical_swipes():
    """Deck cards use MUI sx stacking and allow vertical swipes."""
    source = (
        Path(__file__).resolve().parents[1] / "frontend/src/components/DeckCard.tsx"
    ).read_text()
    assert "'&:nth-of-type(2)'" in source
    assert "'&:nth-of-type(3)'" in source
    assert "touchAction: 'none'" in source
    assert "touchAction: 'pan-y'" in source


def test_deck_shortcuts_ignore_mui_select_roles():
    """Deck keyboard shortcuts yield to MUI select controls, menus and modal overlays."""
    root = Path(__file__).resolve().parents[1] / "frontend/src"
    source = (root / "deck.ts").read_text()
    for role in ("combobox", "listbox", "option", "menu", "menuitem", "dialog", "presentation"):
        assert f'[role="{role}"]' in source
    deck_page = (root / "pages/DeckPage.tsx").read_text()
    assert "if (filtersOpen) return;" in deck_page


def test_layout_and_backup_keep_safe_area_and_visible_errors():
    """Fixed chrome offsets include the safe area and backup restores visible file feedback."""
    root = Path(__file__).resolve().parents[1] / "frontend/src"
    layout = (root / "components/Layout.tsx").read_text()
    assert layout.count("env(safe-area-inset-bottom)") >= 2
    assert layout.count("aria-current={activeTab === tab.to ? 'page' : undefined}") == 2
    assert "'aria-label': 'Menu'" in layout
    backup = (root / "pages/BackupPage.tsx").read_text()
    assert 'aria-label="Arquivo .dump"' in backup
    assert "fileError" in backup


def test_theme_keeps_focus_rings_and_stronger_borders():
    """Theme overrides restore focus-visible outlines, contrast tokens and field borders."""
    root = Path(__file__).resolve().parents[1] / "frontend/src"
    theme = (root / "theme.ts").read_text()
    assert "'&.Mui-focusVisible'" in theme
    assert "'*:focus-visible'" in theme
    assert "primaryMain: { light: 'hsl(212, 100%, 38%)'" in theme
    assert "successMain: { light: 'hsl(144, 70%, 28%)'" in theme
    assert "infoMain: { light: '#0277bd'" in theme
    assert "borderStrong: { light: 'hsl(215, 15%, 55%)', dark: 'hsl(210, 14%, 40%)' }" in theme
    assert "borderColor: 'var(--mui-palette-borderStrong)'" in theme
    assert "backgroundColor: 'transparent'" in theme
    assert "borderRadius: 12,\n        },\n      },\n    },\n    MuiToggleButton" in theme
    assert "modeStorageKey=\"imovel.tema\"" in (root / "main.tsx").read_text()
    toggle = (root / "components/ThemeModeToggle.tsx").read_text()
    assert "aria-label={`Tema: ${currentLabel}`}" in toggle


def test_deck_layout_accounts_for_chrome_and_inline_flash():
    """Deck stage height follows the measured header, and flash stays off the layout flow."""
    root = Path(__file__).resolve().parents[1] / "frontend/src"
    deck_page = (root / "pages/DeckPage.tsx").read_text()
    deck_header = (root / "components/DeckHeader.tsx").read_text()
    deck_stage = (root / "components/DeckStage.tsx").read_text()
    assert "new ResizeObserver(update)" in deck_page
    assert "function stageHeight(hasBanner: boolean, headerHeight: number)" in deck_stage
    assert "calc(100dvh - 57px - 24px - ${headerPx}px - 16px - 57px${bannerOffset}" in deck_stage
    assert "clamp(300px" in deck_stage
    assert "✓ ${savedLabel(flash.tone)} salvo" in deck_header
    assert "DeckFlash" not in deck_page
    assert "DeckFlash" not in deck_header
    assert "total === 1 ? 'restante' : 'restantes'" in deck_header
    assert "Badge" in deck_header
    card = (root / "components/DeckCard.tsx").read_text()
    assert "minHeight: { xs: 96, sm: 120 }" in card
    assert "{card.parking === 1 ? 'vaga' : 'vagas'}" in card
    listing_card = (root / "components/ListingCard.tsx").read_text()
    assert "{card.parking === 1 ? 'vaga' : 'vagas'}" in listing_card
    layout = (root / "components/Layout.tsx").read_text()
    assert "Sem conexão — decisões serão enviadas depois." in layout
    backup = (root / "pages/BackupPage.tsx").read_text()
    assert "1 estado anterior à última restauração" in backup


def test_filter_drawer_and_detail_forms_fit_narrow_screens():
    """Drawer footer respects safe area; search autofocus waits for fine pointers."""
    root = Path(__file__).resolve().parents[1] / "frontend/src"
    filter_form = (root / "components/FilterForm.tsx").read_text()
    assert "useMediaQuery('(pointer: fine)')" in filter_form
    assert "autoFocus={finePointer}" in filter_form
    filter_drawer = (root / "components/FilterDrawer.tsx").read_text()
    assert "pb: 'calc(16px + env(safe-area-inset-bottom))'" in filter_drawer
    assert "flex: 1" in filter_drawer
    assert "'aria-labelledby': 'filter-drawer-title'" in filter_drawer
    assert 'id="filter-drawer-title"' in filter_drawer
    detail = (root / "components/GroupCorrection.tsx").read_text()
    assert 'name="mesclar_busca"' in detail
    assert "fullWidth" in detail
    assert "alignItems: 'flex-start'" in detail
    sections = (root / "pages/NoteForm.tsx").read_text()
    assert 'label="Nota"\n        fullWidth' in sections
    deck_page = (root / "pages/DeckPage.tsx").read_text()
    assert "setFlash((current) => (current?.decidedId === decided ? null : current));" in deck_page


def test_tsx_files_export_single_component_named_after_file():
    """Every .tsx exports one PascalCase component named after its file."""
    src = Path(__file__).resolve().parents[1] / "frontend/src"
    exempt = {"main.tsx", "state.tsx"}
    pattern = re.compile(r"^export (?:function|const) ([A-Z][a-z][A-Za-z0-9]*)", re.MULTILINE)
    for path in sorted(src.rglob("*.tsx")):
        if path.name in exempt:
            continue
        exported = pattern.findall(path.read_text())
        assert exported == [path.stem], f"{path}: {exported}"


def test_recent_pagination_uses_a_keyset_cursor(client, monkeypatch, settings):
    """Recent pagination returns a keyset cursor."""
    from imovel.web.queries import card_payload

    _login(client)
    with session_scope(settings) as session:
        card = card_payload(session.get(Listing, 1), None, 1)

    def fake_fetch_cards(_session, _filters, *, mode, page, sort, with_total, settings=None, **kwargs):
        return [card], True, 1

    monkeypatch.setattr("imovel.api.listings.fetch_cards", fake_fetch_cards)
    response = client.get("/api/listings", params={"mode": "novos", "sort": "recent"})
    assert response.status_code == 200
    assert response.json()["next_cursor"] == f"{card['first_seen_at'].isoformat()}:1"


def test_price_pagination_uses_a_keyset_cursor(client, monkeypatch, settings):
    """Price pagination returns a keyset cursor."""
    from imovel.web.queries import card_payload

    _login(client)
    with session_scope(settings) as session:
        card = card_payload(session.get(Listing, 1), None, 1)

    def fake_fetch_cards(_session, _filters, *, mode, page, sort, with_total, settings=None, **kwargs):
        return [card], True, 1

    monkeypatch.setattr("imovel.api.listings.fetch_cards", fake_fetch_cards)
    response = client.get("/api/listings", params={"mode": "novos", "sort": "price"})
    assert response.status_code == 200
    assert f"cursor={card['price']}:1" in f"cursor={response.json()['next_cursor']}"


def test_price_keyset_does_not_repeat_equal_prices(client, settings):
    """Price keyset does not repeat equal prices."""
    from imovel.web.queries import fetch_cards

    with session_scope(settings) as session:
        for index in range(25):
            session.add(
                Listing(
                    source_id="agency",
                    external_id=f"price-{index}",
                    url=f"https://example.com/imovel/price-{index}",
                    title="Mesmo preço",
                    price=Decimal("400000"),
                    is_active=True,
                )
            )
    with session_scope(settings) as session:
        first, has_next, _ = fetch_cards(session, Filters(), sort="price")
        last = first[-1]
        cursor = f"{last['price']}:{last['id']}"
        second, _, _ = fetch_cards(session, Filters(), sort="price", cursor=cursor)

    assert has_next is True
    assert len(first) == 20
    assert len(second) >= 5
    assert {card["id"] for card in first}.isdisjoint({card["id"] for card in second})


def test_bulk_apply_rejects_a_changed_preview(client):
    """Bulk apply rejects a changed preview."""
    _login(client)
    preview = _preview(client, "no")
    assert preview["token"]

    response = client.post(
        "/api/bulk/apply",
        json={"decision": "no", "q": "", "token": secrets.token_hex(8)},
    )

    assert response.status_code == 409
    with session_scope(client.app.state.settings) as session:
        assert (
            session.scalar(select(func.count()).select_from(TriageEvent).where(TriageEvent.decision == "no"))
            == 0
        )


def test_safety_dump_can_be_restored_without_downloading(client):
    """Safety dump can be restored without downloading."""
    _login(client)
    manager = client.app.state.backup
    path = manager._safety_path()
    manager.dump(path)

    response = client.post(
        f"/api/backup/safety/{path.name}/restore",
        json={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_criteria_admin_rejects_inverted_prices():
    """Criteria admin rejects an inverted price window."""
    from starlette.exceptions import HTTPException

    from imovel.admin import _validate_criteria

    data = {"min_price": Decimal("500"), "max_price": Decimal("100")}
    with pytest.raises(HTTPException):
        _validate_criteria(data)


def test_criteria_admin_rejects_non_list_json():
    """Criteria admin rejects a non-list JSON field."""
    from starlette.exceptions import HTTPException

    from imovel.admin import _validate_criteria

    with pytest.raises(HTTPException):
        _validate_criteria({"property_types": "house"})


def test_repeated_undo_updates_detail_state(client):
    """Repeated undo updates the detail state back to unclassified."""
    _login(client)
    for decision in ("yes", "no", "maybe"):
        saved = _triage(client, 1, decision)
        assert saved.status_code == 200
        assert saved.json()["interested"] == decision
        undone = client.post("/api/listings/1/undo", json={})
        assert undone.status_code == 200
        assert undone.json()["interested"] is None
        assert undone.json()["card"]["seen"] is False
    assert 1 in _card_ids(client, "novos")


def test_invalid_safety_dump_is_rejected_before_replacement(client):
    """Invalid safety dump is rejected before replacement."""
    _login(client)
    manager = client.app.state.backup
    path = manager._safety_path()
    path.write_bytes(b"invalid archive")
    response = client.post(
        f"/api/backup/safety/{path.name}/restore",
        json={"password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
    )
    assert response.status_code == 400
    assert "arquivo inválido" in response.json()["detail"]
    assert len(manager.safety_dumps()) == 1
    assert 1 in _card_ids(client, "novos")


@pytest.mark.parametrize("sort", ["recent", "ppm2"])
def test_cursor_tracks_sql_order_across_ties(client, settings, monkeypatch, sort):
    """Cursor tracks sql order across ties."""
    from urllib.parse import parse_qs, urlsplit

    from imovel.web import queries
    from imovel.web.state import next_list_url

    monkeypatch.setattr(queries, "PAGE_SIZE", 1)
    with session_scope(settings) as session:
        now = datetime.now(UTC)
        for i, row in enumerate(session.scalars(select(Listing).order_by(Listing.id))):
            row.first_seen_at = now - timedelta(days=i)
            row.area_usable = row.area_land = None
            row.area_total = 100
            row.price = 100040 + i
        session.add(
            Listing(
                source_id="agency",
                external_id="third",
                url="https://example.com/3",
                first_seen_at=now,
                price=100040,
                area_total=100,
            )
        )
        session.flush()
        cursor = None
        ids = []
        for _ in range(3):
            cards, _, _ = queries.fetch_cards(session, Filters(), sort=sort, cursor=cursor)
            ids.append(cards[0]["id"])
            url = next_list_url("/novos", cards, "", sort, 1)
            cursor = parse_qs(urlsplit(url).query)["cursor"][0]
        assert ids == [3, 1, 2]


def test_prune_then_undo_keeps_the_replay_baseline(client):
    """Pruning old events must preserve the state needed by later undos."""
    from imovel.maintenance import prune

    _login(client)
    _triage(client, 1, "yes")
    _triage(client, 1, "yes")
    client.post("/api/listings/1/undo", json={})
    prune(client.app.state.settings, keep_events=2)

    _triage(client, 1, "no")
    client.post("/api/listings/1/undo", json={})

    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row.seen is True
        assert row.interested == "yes"


def test_legacy_undo_reset_is_not_replayed_as_stack_pop(client, settings):
    """Legacy 'undo' events cleared the classification; new undo_stack events pop."""
    _login(client)
    with session_scope(settings) as session:
        session.add_all(
            [
                TriageEvent(listing_id=1, decision="yes"),
                TriageEvent(listing_id=1, decision="no"),
                TriageEvent(listing_id=1, decision="undo"),
            ]
        )
    _triage(client, 1, "maybe")
    client.post("/api/listings/1/undo", json={})

    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row.seen is False
        assert row.interested is None


def test_login_requires_the_session_csrf_token(client):
    """GET /api/session issues the token cookie and POST /api/login requires the header."""
    session = client.get("/api/session")
    assert session.status_code == 200
    token = session.json()["csrf"]
    assert token
    assert "session" in session.cookies

    missing = client.post(
        "/api/login", json={"username": "admin", "password": ADMIN_PASSWORD}
    )
    assert missing.status_code == 400
    assert missing.json()["detail"] == "sessão expirada; recarregue a página"

    ok = client.post(
        "/api/login",
        json={"username": "admin", "password": ADMIN_PASSWORD},
        headers={"X-CSRF-Token": token},
    )
    assert ok.status_code == 200
    assert ok.json()["authenticated"] is True


def test_offline_queue_discards_permanent_errors_and_retries_csrf_once():
    """Queued decisions reject only triage-proven errors and never blind-retry CSRF."""
    source = (
        Path(__file__).resolve().parents[1] / "frontend/src/state.tsx"
    ).read_text(encoding="utf-8")
    assert "CSRF_EXPIRED_MESSAGE = 'sessão expirada; recarregue a página'" in source
    assert "async function refreshSession" in source
    assert "const INVALID_DECISION_MESSAGE = 'decisão inválida';" in source
    assert "const LISTING_NOT_FOUND_MESSAGE = 'imóvel não encontrado';" in source
    assert "function isTriagedDecisionFailure(error: ApiError): boolean" in source
    assert "if (error.status === 422) return true;" in source
    assert "error.status === 404 && error.message === LISTING_NOT_FOUND_MESSAGE" in source
    assert "error.status === 400 && error.message === INVALID_DECISION_MESSAGE" in source
    assert "sendQueuedDecision(item, info.database_epoch, 1)" not in source
    assert "function classifyDecisionError(error: unknown): DecisionFailure" in source
    assert "if (failure !== 'refreshed') return failure;" in source
    assert "if (sessionRequestGeneration !== request) return null;" in source
    assert "const currentEpoch = getDatabaseEpoch() || databaseEpoch;" in source
    assert "if (!item.epoch && currentEpoch !== databaseEpoch) return 'stale';" in source
    api = (
        Path(__file__).resolve().parents[1] / "frontend/src/api.ts"
    ).read_text(encoding="utf-8")
    assert "export function getDatabaseEpoch(): string" in api


def test_epoch_change_reloads_before_publishing_the_new_session():
    """A different session epoch asks for a reload without publishing token/epoch."""
    root = Path(__file__).resolve().parents[1]
    module = (root / "frontend/src/sessionEpoch.ts").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ applySessionEpoch }} from {json.dumps(module)};

const calls = [];
let epoch = 'A';
let csrf = 'old-token';
const deps = {{
  currentEpoch: () => epoch,
  markLegacyBaseline: (value) => {{
    calls.push(`baseline:${{value}}`);
    return true;
  }},
  reload: () => calls.push('reload'),
  publish: (info) => {{
    calls.push(`publish:${{info.database_epoch}}:${{info.csrf}}`);
    epoch = info.database_epoch;
    csrf = info.csrf;
  }},
}};

assert.equal(applySessionEpoch({{ database_epoch: 'B', csrf: 'new-token' }}, deps), 'reloading');
assert.deepEqual(calls, ['baseline:A', 'reload']);
assert.equal(epoch, 'A');
assert.equal(csrf, 'old-token');

calls.length = 0;
assert.equal(applySessionEpoch({{ database_epoch: 'A', csrf: 'fresh-token' }}, deps), 'applied');
assert.deepEqual(calls, ['publish:A:fresh-token']);
assert.equal(csrf, 'fresh-token');

calls.length = 0;
const blocked = {{ ...deps, markLegacyBaseline: () => false }};
assert.equal(applySessionEpoch({{ database_epoch: 'B', csrf: 'new-token' }}, blocked), 'blocked');
assert.deepEqual(calls, []);
assert.equal(epoch, 'A');
"""
    result = subprocess.run(  # nosec B603, B607 - fixed Node executable and literal script
        ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_blocked_or_foreign_epoch_queue_drain_requires_server_confirmation():
    """A blocked tab does not drain and mismatched epochs are confirmed before deletion."""
    state = (
        Path(__file__).resolve().parents[1] / "frontend/src/state.tsx"
    ).read_text(encoding="utf-8")
    assert "let epochHandoffBlocked = false;" in state
    assert "epochHandoffBlocked = !saved;" in state
    assert "if (epochHandoffBlocked) return false;" in state
    assert "if (epochHandoffBlocked || flushing.current" in state
    assert "queueNeedsEpochConfirmation(queue, databaseEpoch)" in state
    assert "return confirmed !== null && confirmed.database_epoch === databaseEpoch;" in state
    assert "if (!(await confirmQueueEpoch(readQueue(), databaseEpoch))) return counts;" in state
    assert "window.localStorage.removeItem(QUEUE_KEY)" not in state
    assert "writeQueue(tagged)" not in state
    assert "window.localStorage.setItem(LEGACY_QUEUE_EPOCH_KEY, epoch);" in state


def test_queue_read_modify_write_is_serialized_across_tabs():
    """Every queue mutation runs under a cross-tab Web Lock with a local fallback."""
    state = (
        Path(__file__).resolve().parents[1] / "frontend/src/state.tsx"
    ).read_text(encoding="utf-8")
    assert "function withQueueLock<T>(operation: () => T): Promise<T>" in state
    assert "function localQueueExclusive<T>(run: () => Promise<T>): Promise<T>" in state
    assert "locks.request(QUEUE_LOCK_NAME, () => {" in state
    assert "if (started) throw error;" in state
    assert "return localQueueExclusive(run);" in state
    assert "localQueueLock = result.then(" in state
    assert state.count("withQueueLock(() => {") == 3


def test_csrf_token_change_does_not_restart_the_offline_flush():
    """Flush reads the CSRF token via a ref so token rotation alone does not redrain."""
    state = (
        Path(__file__).resolve().parents[1] / "frontend/src/state.tsx"
    ).read_text(encoding="utf-8")
    assert "const csrfRef = useRef(csrf);" in state
    assert "csrfRef.current = csrf;" in state
    assert (
        "if (epochHandoffBlocked || flushing.current || !navigator.onLine || !csrfRef.current) return;"
        in state
    )
    assert "}, [databaseEpoch, showToast]);" in state
    assert "}, [csrf, databaseEpoch, showToast]);" not in state


def test_purpose_is_truncated_in_raw_and_stored_listing():
    """PURPOSE column is VARCHAR(20) and both boundaries truncate it."""
    assert STRING_LIMITS["purpose"] == 20
    raw = RawListing(external_id="1", url="https://example.com/1", purpose="v" * 40)
    assert raw.purpose == "v" * 20
    listing = Listing(
        source_id="s",
        external_id="1",
        url="https://example.com/1",
        purpose="w" * 40,
    )
    assert listing.purpose == "w" * 20


def test_price_per_sqm_rejects_non_positive_price_and_area():
    """Listing.price_per_sqm returns None for price <= 0 and area <= 0."""
    getter = Listing.price_per_sqm.fget

    def listing(price, area_usable, area_land=None, area_total=None):
        return SimpleNamespace(
            price=price,
            area_usable=area_usable,
            area_land=area_land,
            area_total=area_total,
        )

    assert getter(listing(Decimal("-1"), Decimal("10"))) is None
    assert getter(listing(Decimal("100"), Decimal("-10"))) is None
    assert getter(listing(Decimal("100"), None, Decimal("-1"))) is None
    assert getter(listing(Decimal("100"), None, None, Decimal("0"))) is None
    assert getter(listing(Decimal("100"), Decimal("10"))) == Decimal("10.00")


def test_link_revalidation_shares_app_client_and_closes_on_shutdown(settings, monkeypatch):
    """Two background revalidations reuse the app-state client, closed at shutdown."""
    from imovel.api.listings import _revalidate_off_request

    app = create_app(settings, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    shared = app.state.link_client
    seen = []

    def fake_probe(url, _settings, client=None, **_kwargs):
        seen.append(client)
        return 200

    monkeypatch.setattr("imovel.api.listings.probe_status", fake_probe)
    closed = []
    monkeypatch.setattr(shared, "close", lambda: closed.append(True))
    with TestClient(app):
        with session_scope(settings) as session:
            session.add(
                Source(id="agency", name="Agência", type="json_ld", config={}, enabled=True)
            )
            session.add_all(
                [
                    Listing(
                        source_id="agency",
                        external_id="1",
                        url="https://example.com/imovel/1",
                        is_active=True,
                    ),
                    Listing(
                        source_id="agency",
                        external_id="2",
                        url="https://example.com/imovel/2",
                        is_active=True,
                    ),
                ]
            )
        _revalidate_off_request(settings, 1, app.state.backup, shared)
        _revalidate_off_request(settings, 2, app.state.backup, shared)
        assert seen == [shared, shared]
    assert closed == [True]


def test_bulk_preview_returns_active_filters_for_the_confirmation_panel(client):
    """Bulk preview payload includes every active filter for display before confirming."""
    _login(client)
    preview = _preview(
        client,
        "no",
        "preco_min=100000&preco_max=600000&quartos=2&vagas=1&area_min=70"
        "&terreno_min=150&ppm2_max=6000&tipo=house&fonte=agency&bairro=Centro"
        "&q=casa&desconto=1",
    )
    filters = preview["filters"]
    assert filters["min_price"] == "100000"
    assert filters["max_price"] == "600000"
    assert filters["bedrooms"] == 2
    assert filters["parking"] == 1
    assert filters["area_min"] == "70"
    assert filters["land_min"] == "150"
    assert filters["max_ppm2"] == "6000"
    assert filters["property_type"] == "house"
    assert filters["source_id"] == "agency"
    assert filters["neighborhoods"] == ["Centro"]
    assert filters["q"] == "casa"
    assert filters["has_drop"] is True

    panel = (
        Path(__file__).resolve().parents[1] / "frontend/src/pages/BulkPreviewPanel.tsx"
    ).read_text(encoding="utf-8")
    for label in (
        "Preço mín.",
        "Preço máx.",
        "Quartos:",
        "Vagas:",
        "Área útil:",
        "Terreno:",
        "R$/m² máx.:",
        "Tipo:",
        "Fonte:",
        "Bairros:",
        "Busca:",
        "Com queda de preço",
        "todos os imóveis não vistos",
    ):
        assert label in panel
    assert "brlOrDash" in panel
    assert "areaOrDash" in panel
    assert "typeLabel" in panel


def test_admin_export_uses_detail_financial_fields(client):
    """Admin CSV export gets condo/iptu/land fallbacks from ListingDetail."""
    _login(client)
    with session_scope(client.app.state.settings) as session:
        session.add(
            ListingDetailRow(
                listing_id=2,
                description="Detalhe",
                photos=[],
                condo_fee=Decimal("450"),
                iptu=Decimal("120"),
                area_land=Decimal("250"),
            )
        )
    body = client.get("/admin/listing/export/csv").text.lstrip("\ufeff")
    header = body.splitlines()[0].split(";")
    row = next(line.split(";") for line in body.splitlines() if "example.com/imovel/2" in line)
    values = dict(zip(header, row, strict=False))
    assert values["condo_fee"] == "450"
    assert values["iptu"] == "120"
    assert values["area_land"] == "250"


def test_session_and_ui_use_the_configured_city(client):
    """The session exposes Settings.city and the UI reads it instead of hardcoding Rio Claro."""
    assert client.get("/api/session").json()["city"] == "Rio Claro"
    client.app.state.settings.city = "Campinas"
    assert client.get("/api/session").json()["city"] == "Campinas"
    root = Path(__file__).resolve().parents[1] / "frontend"
    sources = {
        rel: (root / rel).read_text(encoding="utf-8")
        for rel in (
            "src/components/Layout.tsx",
            "src/components/AuthLayout.tsx",
            "src/pages/DetailHeader.tsx",
            "src/pages/LoginPage.tsx",
            "src/pages/SetupPage.tsx",
            "index.html",
        )
    }
    assert "appName(session?.city)" in sources["src/components/Layout.tsx"]
    assert "appName(city)" in sources["src/components/AuthLayout.tsx"]
    assert "city={session?.city}" in sources["src/pages/LoginPage.tsx"]
    assert "city={session?.city}" in sources["src/pages/SetupPage.tsx"]
    assert "listing.neighborhood ?? session?.city ?? listing.city" in sources["src/pages/DetailHeader.tsx"]
    assert "Rio Claro" not in sources["index.html"]


def test_detail_history_group_and_navigation_links_render_from_base():
    """History/group come from the base payload; group/admin links are present."""
    root = Path(__file__).resolve().parents[1] / "frontend/src"
    page = (root / "pages/DetailPage.tsx").read_text(encoding="utf-8")
    hooks = (root / "pages/detailHooks.ts").read_text(encoding="utf-8")
    group = (root / "components/GroupSection.tsx").read_text(encoding="utf-8")
    layout = (root / "components/Layout.tsx").read_text(encoding="utf-8")
    assert "<GroupSection group={data.group} />" in page
    assert "<HistorySection history={data.history} tz={tz} />" in page
    assert "setEnriched((previous) => previous || base.enriched);" in hooks
    assert "to={`/imovel/${other.id}`}" in group
    assert 'href="/admin"' in layout


def test_document_title_changes_by_route_and_city():
    """Page titles follow the route and the configured city."""
    root = Path(__file__).resolve().parents[1]
    module = (root / "frontend/src/pageTitle.ts").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{ pageTitle }} from {json.dumps(module)};
assert.equal(pageTitle('/novos', 'Campinas'), 'Novos · Imóveis Campinas');
assert.equal(pageTitle('/deck', 'Campinas'), 'Deck · Imóveis Campinas');
assert.equal(pageTitle('/interessados', 'Campinas'), 'Interessados · Imóveis Campinas');
assert.equal(pageTitle('/backup', 'Campinas'), 'Backup · Imóveis Campinas');
assert.equal(pageTitle('/status', 'Campinas'), 'Status · Imóveis Campinas');
assert.equal(pageTitle('/login', 'Campinas'), 'Entrar · Imóveis Campinas');
assert.equal(pageTitle('/imovel/42', 'Campinas'), 'Imóvel · Imóveis Campinas');
assert.equal(pageTitle('/outra', ''), 'Imóveis');
assert.equal(pageTitle('/novos/', 'Campinas'), 'Novos · Imóveis Campinas');
assert.equal(pageTitle('/Novos/', 'Campinas'), 'Novos · Imóveis Campinas');
assert.equal(pageTitle('/IMOVEL/42/', 'Campinas'), 'Imóvel · Imóveis Campinas');
assert.equal(pageTitle('/Configuracoes/Telegram/', 'Campinas'), 'Telegram · Imóveis Campinas');
assert.equal(pageTitle('/', 'Campinas'), 'Imóveis Campinas');
"""
    result = subprocess.run(  # nosec B603, B607 - fixed Node executable and literal script
        ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    app = (root / "frontend/src/App.tsx").read_text(encoding="utf-8")
    assert "document.title = pageTitle(location.pathname, session?.city);" in app
    form = (root / "frontend/src/components/FilterForm.tsx").read_text(encoding="utf-8")
    assert 'className="filter-grid"' in form
    assert "renderOption" in form
    assert "disableCloseOnSelect" in form
    assert 'aria-hidden="true"' in form
    assert "<Checkbox checked={selected}" not in form


def test_detail_base_includes_local_history_group_and_description(client):
    """The base detail payload already exposes local group, history and description."""
    from imovel.models import PriceHistory

    _login(client)
    with session_scope(client.app.state.settings) as session:
        session.add(PriceHistory(listing_id=1, price=Decimal("400000")))
        session.get(Listing, 1).description = "Descrição local"
    payload = client.get("/api/listings/1").json()
    assert payload["description"] == "Descrição local"
    assert [other["id"] for other in payload["group"]] == [2]
    assert len(payload["history"]) == 1


def test_bulk_conflict_requires_matching_filters_and_panel_guards_missing_payload():
    """Conflict responses without filters require a fresh preview; old APIs do not crash."""
    hooks = (
        Path(__file__).resolve().parents[1] / "frontend/src/pages/listHooks.ts"
    ).read_text(encoding="utf-8")
    panel = (
        Path(__file__).resolve().parents[1] / "frontend/src/pages/BulkPreviewPanel.tsx"
    ).read_text(encoding="utf-8")
    assert "if (!body.token || !body.decision || !isFiltersPayload(filters)) return null;" in hooks
    assert "q: bulkPreview.q, token: bulkPreview.token, decision: bulkPreview.decision" in hooks
    assert "q: data.query, token: bulkPreview.token" not in hooks
    assert "if (err instanceof ApiError && err.status === 409) setBulkPreview(null);" in hooks
    assert "const hasFilters = preview.filters !== undefined;" in panel
    assert "Filtros indisponíveis" in panel
    assert "disabled={busy || preview.too_many || !hasFilters}" in panel
