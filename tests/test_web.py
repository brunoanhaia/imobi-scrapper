"""Web interface tests: auth, list, triage, undo, detail and image fallback."""

from __future__ import annotations

import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from selectolax.lexbor import LexborHTMLParser
from sqlalchemy import func, select

from imovel import __version__
from imovel.config import Settings
from imovel.db import session_scope
from imovel.detail import ListingDetail
from imovel.models import Listing, Source, Triage, TriageEvent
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
    monkeypatch.setattr("imovel.web.listings_routes.probe_status", lambda *args, **kwargs: 200)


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

    monkeypatch.setattr("imovel.web.detail_routes.fetch_detail", fake_detail)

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


def _login(client: TestClient) -> None:
    response = client.post(
        "/login", data={"username": "admin", "password": ADMIN_PASSWORD}, follow_redirects=False  # nosec B105
    )
    assert response.status_code == 303
    # The triage UI writes the session CSRF token into the base template; HTMX sends it as a
    # header, so do the same for the plain TestClient requests that follow. The detail page is
    # used because it renders the base without warming the filter-options cache.
    page = client.get("/imovel/1")
    match = re.search(r'name="csrf-token" content="([^"]+)"', page.text)
    if match is not None:
        client.headers["X-CSRF-Token"] = match.group(1)


def _admin_csrf(client: TestClient) -> None:
    """Fetch the admin login page, which sets the double-submit cookie and meta token."""
    response = client.get("/admin/login")
    match = re.search(r'name="admin-csrf-token" content="([^"]+)"', response.text)
    assert match is not None
    client.headers["X-CSRF-Token"] = match.group(1)


def test_requires_login(client):
    """Requires login."""
    response = client.get("/novos", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_htmx_requires_login_uses_hx_redirect(client):
    """Htmx requires login uses hx redirect."""
    response = client.get(
        "/novos", headers={"HX-Request": "true"}, follow_redirects=False
    )
    assert response.status_code == 401
    assert response.headers["hx-redirect"] == "/login"


def test_login_rejects_wrong_password(client):
    """Login rejects wrong password."""
    response = client.post(
        "/login",
        data={"username": "admin", "password": "wrong-password"},  # nosec B105 - test only
    )
    assert response.status_code == 401


def test_login_accepts_admin_credentials(client):
    """Login accepts admin credentials."""
    _login(client)
    assert client.get("/novos").status_code == 200


def test_login_is_rate_limited(client):
    """Too many failures lock the IP even for the right password."""
    for _ in range(5):
        response = client.post(
            "/login",
            data={"username": "admin", "password": "wrong-password"},  # nosec B105 - test only
        )
        assert response.status_code == 401

    response = client.post(
        "/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
    )
    assert response.status_code == 429


def test_logout_is_post_only(client):
    """Logout only accepts POST and then requires a new login."""
    _login(client)
    assert client.get("/logout", follow_redirects=False).status_code == 405
    response = client.post("/logout", follow_redirects=False)
    assert response.status_code == 303
    assert client.get("/novos", follow_redirects=False).status_code == 303


def test_readyz_checks_the_database(client):
    """Readiness succeeds when the database answers."""
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_readyz_reports_unavailable_when_the_database_fails(client, monkeypatch):
    """Readiness returns 503 when the database cannot be queried."""
    import imovel.server as server

    class BrokenScope:
        """Context manager that fails as soon as the database is entered."""

        def __init__(self, _settings) -> None:
            self.settings = _settings

        def __enter__(self):
            """Raise to simulate a database that is not reachable."""
            raise RuntimeError("database is down")

        def __exit__(self, *_exc) -> bool:
            """Do not swallow the simulated failure."""
            return False

    monkeypatch.setattr(server, "session_scope", BrokenScope)
    response = client.get("/readyz")
    assert response.status_code == 503


def test_version_endpoint(client):
    """The explicit version endpoint exposes the packaged version."""
    response = client.get("/version")
    assert response.status_code == 200
    assert response.json()["version"] == __version__


def test_base_template_exposes_version(client):
    """The UI carries the version in a meta tag and in the topbar."""
    body = client.get("/login").text
    assert f'name="app-version" content="{__version__}"' in body
    assert f"v{__version__}" in body


def test_list_shows_cards_with_price_and_neighborhood(client):
    """List shows cards with price and neighborhood."""
    _login(client)
    body = client.get("/novos").text
    assert 'id="card-1"' in body
    assert 'id="card-2"' in body
    assert "R$ 450.000" in body
    assert "2 sites" in body  # same group_key on two sources


def test_filters_apply(client):
    """Filters apply."""
    _login(client)
    body = client.get("/novos?preco_max=400000").text
    assert 'id="card-2"' in body
    assert 'id="card-1"' not in body


def test_filter_options_are_cached(client, monkeypatch):
    """The filter options are computed once per short TTL, not on every page."""
    _login(client)

    import imovel.web.queries as queries

    calls: list[int] = []
    real = queries._load_filter_options

    def counted(session):
        calls.append(1)
        return real(session)

    monkeypatch.setattr(queries, "_load_filter_options", counted)
    client.get("/novos")
    client.get("/novos")

    assert calls == [1]


def test_triage_stores_classified_at_and_undo_clears_it(client):
    """Triaging records the classification time; undo clears it."""
    _login(client)

    client.post("/triagem/1", data={"decision": "no", "mode": "novos"})
    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row is not None
        assert row.classified_at is not None

    client.post("/triagem/1/undo", data={"mode": "novos"})
    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row is not None
        assert row.classified_at is None


def test_htmx_triage_removes_the_card(client):
    """The HTMX response deletes the triaged card out-of-band."""
    _login(client)

    response = client.post(
        "/triagem/1",
        data={"decision": "no", "mode": "novos"},
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert 'id="card-1"' in response.text
    assert 'hx-swap-oob="delete"' in response.text


def test_htmx_detail_triage_does_not_remove_a_card(client):
    """Detail triage must not try to delete a list card."""
    _login(client)

    response = client.post(
        "/triagem/1",
        data={"decision": "no", "mode": "detail"},
        headers={"HX-Request": "true"},
    )

    assert 'hx-swap-oob="delete"' not in response.text


def test_detail_shows_inserted_and_classified_times(client):
    """The detail page shows when the listing was inserted and classified."""
    _login(client)
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})

    body = client.get("/imovel/1").text

    assert "Inserido" in body
    assert "Classificado" in body


def test_bulk_preview_counts_scoped_listings(client):
    """The preview counts only unseen listings matching the filters."""
    _login(client)

    response = client.post(
        "/triagem/lote/preview",
        data={"q": "bairro=Centro", "decision": "no", "next": "/novos"},
    )

    assert response.status_code == 200
    assert "<b>1</b> imóvel" in response.text


def _preview_token(client, query=""):
    preview = client.post("/triagem/lote/preview", data={"decision": "no", "q": query})
    return LexborHTMLParser(preview.text).css_first('input[name="token"]').attributes["value"]


def test_bulk_apply_marks_only_matching_unseen(client):
    """Bulk apply updates the filtered unseen listings only."""
    _login(client)

    response = client.post(
        "/triagem/lote/aplicar",
        data={"q": "bairro=Centro", "decision": "no", "next": "/novos",
              "token": _preview_token(client, "bairro=Centro")},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "bulk=no" in response.headers["location"]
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
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})

    client.post("/triagem/lote/aplicar", data={"decision": "no", "token": _preview_token(client)})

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

    response = client.post(
        "/triagem/lote/aplicar", data={"decision": "talvez", "next": "/novos"}
    )

    assert response.status_code == 400


def test_list_shows_bulk_actions(client):
    """The novos list exposes the bulk action form."""
    _login(client)
    body = client.get("/novos").text
    assert "Ações em lote" in body
    assert 'name="decision"' in body


def test_bulk_notice_is_rendered(client):
    """After applying, the list shows how many listings were processed."""
    _login(client)
    body = client.get("/novos?bulk=no&count=1").text
    assert "Ação em lote (Remover)" in body


def test_triage_yes_moves_listing_to_interessados(client):
    """Triage yes moves listing to interessados."""
    _login(client)
    listing_id = 1

    response = client.post(
        f"/triagem/{listing_id}", data={"decision": "yes", "mode": "novos"}
    )
    assert response.status_code == 200
    assert "Desfazer" in response.text

    novos = client.get("/novos").text
    assert 'id="card-1"' not in novos

    interessados = client.get("/interessados").text
    assert 'id="card-1"' in interessados


def test_triage_maybe_goes_to_talvez(client):
    """Triage maybe goes to talvez."""
    _login(client)
    client.post("/triagem/1", data={"decision": "maybe", "mode": "novos"})
    assert 'id="card-1"' in client.get("/talvez").text
    assert 'id="card-1"' not in client.get("/interessados").text


def test_undo_restores_listing_to_novos(client):
    """Undo restores listing to novos."""
    _login(client)
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})
    assert 'id="card-1"' not in client.get("/novos").text

    response = client.post("/triagem/1/undo", data={"mode": "novos"})
    assert response.status_code == 200
    assert 'id="card-1"' in client.get("/novos").text


def test_undo_oob_swap_keeps_the_card_wrapper(client):
    """htmx inserts the children of an OOB element, so the article needs a wrapper."""
    _login(client)
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})

    response = client.post("/triagem/1/undo", data={"mode": "novos"})

    assert response.status_code == 200
    swap = LexborHTMLParser(response.text).css_first('[hx-swap-oob="afterbegin:#cards"]')
    assert swap is not None
    assert swap.tag != "article"
    assert swap.css_first("article#card-1") is not None


def test_undo_in_detail_mode_skips_the_list_swap(client):
    """The detail page has no #cards target, so the undo response must not swap a card."""
    _login(client)
    client.post("/triagem/1", data={"decision": "yes", "mode": "detail"})

    response = client.post("/triagem/1/undo", data={"mode": "detail"})

    assert response.status_code == 200
    assert "afterbegin:#cards" not in response.text


def test_login_page_hides_the_logout_form(client):
    """Unauthenticated visitors see no logout action in the header."""
    body = client.get("/login").text
    assert 'action="/logout"' not in body


def test_triage_rejects_unknown_decision(client):
    """Triage rejects unknown decision."""
    _login(client)
    assert client.post("/triagem/1", data={"decision": "banana"}).status_code == 400


def test_triage_unknown_listing(client):
    """Triage unknown listing."""
    _login(client)
    assert client.post("/triagem/999", data={"decision": "yes"}).status_code == 404


def test_detail_renders_instantly_without_touching_the_portal(client, monkeypatch):
    """Detail renders instantly without touching the portal."""
    _login(client)

    def boom(*_args, **_kwargs):
        raise AssertionError("the main page must not wait for the external fetch")

    monkeypatch.setattr("imovel.web.detail_routes.fetch_detail", boom)
    response = client.get("/imovel/1")

    assert response.status_code == 200
    assert 'id="detail-extra"' in response.text
    assert "450.000" in response.text
    # The outbound link must not wait for the extra (HTMX) request.
    assert "Ver no site" in response.text
    assert 'id="detail-link"' in response.text
    assert 'href="https://example.com/imovel/1"' in response.text


def test_detail_extra_enriches_the_page(client):
    """Detail extra enriches the page."""
    _login(client)
    body = client.get("/imovel/1/extra").text
    assert "Descrição completa do imóvel." in body
    assert "Também anunciado em" in body
    assert "250 m²" in body
    assert "450" in body  # condo fee from the on-demand detail
    assert 'id="detail-link"' in body


def test_image_proxy_falls_back_to_placeholder(client):
    """Image proxy falls back to placeholder."""
    _login(client)
    response = client.get("/img", params={"u": "http://insecure.example.com/a.jpg"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")


def test_image_proxy_requires_authentication(client):
    """The image proxy is not an open endpoint."""
    response = client.get("/img", params={"u": "http://insecure.example.com/a.jpg"})
    assert response.status_code == 403


def test_deck_renders_one_card_per_group(client):
    """Deck renders one card per group."""
    _login(client)
    body = client.get("/deck").text
    assert 'id="deck"' in body
    assert body.count('class="deck-card') == 1  # the two listings share a group
    assert 'id="deck-progress">1</span>' in body  # the SQL count sees one group
    assert "deck-enhance.js" in body
    assert 'name="decision"' in body
    assert 'name="next"' in body


def test_novos_counter_matches_the_rendered_cards(client):
    """The list header counts every rendered row; the deck still counts unique groups."""
    _login(client)

    list_body = client.get("/novos").text
    deck_body = client.get("/deck").text

    assert 'id="listing-count">2</span>' in list_body  # two listings, even in one group
    assert 'id="deck-progress">1</span>' in deck_body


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
    body = client.get("/deck").text
    assert 'id="deck-progress">2</span>' in body  # one group plus one ungrouped listing


def test_htmx_cards_partial_skips_count_and_filter_options(client, monkeypatch):
    """Infinite scroll renders only cards: it must not run COUNT or the filter GROUP BYs."""
    _login(client)

    import imovel.web.queries as queries

    def boom(*_args, **_kwargs):
        raise AssertionError("the cards partial must not run this query")

    monkeypatch.setattr("imovel.web.listings_routes.filter_options", boom)
    monkeypatch.setattr(queries, "_count_groups", boom)

    response = client.get("/novos", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert 'id="card-1"' in response.text


def test_maintenance_flag_file_blocks_pages(client):
    """A second worker (or a restart) must see the flag file written by the restore."""
    _login(client)
    flag = client.app.state.backup.flag
    flag.write_text("restore", encoding="utf-8")
    try:
        assert client.get("/novos").status_code == 503
        assert client.get("/healthz").status_code == 200
    finally:
        flag.unlink(missing_ok=True)
    assert client.get("/novos").status_code == 200


def test_deck_uses_the_large_photo(client):
    """Deck uses the large photo."""
    _login(client)
    body = client.get("/deck").text
    assert "2-large.jpg" in body
    assert "w=1200" in body


def test_deck_form_post_redirects_with_flash(client):
    """Deck form post redirects with flash."""
    _login(client)
    response = client.post(
        "/triagem/1",
        data={"decision": "yes", "next": "/deck"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/deck?")
    assert "flash=yes" in response.headers["location"]

    page = client.get(response.headers["location"]).text
    assert "Interessa salvo" in page


def test_deck_rejects_absolute_redirect(client):
    """Deck rejects absolute redirect."""
    _login(client)
    response = client.post(
        "/triagem/1",
        data={"decision": "yes", "next": "https://evil.example.com/"},
        follow_redirects=False,
    )

    assert response.status_code == 200  # no redirect for untrusted targets


def test_deck_failure_renders_the_same_card_again(client):
    """Deck failure renders the same card again."""
    _login(client)
    response = client.post(
        "/triagem/999",
        data={"decision": "yes", "next": "/deck"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    location = response.headers["location"]
    assert "flash=error" in location
    assert "card=999" in location


def test_deck_failed_card_is_rendered_with_the_flag(client):
    """Deck failed card is rendered with the flag."""
    _login(client)
    page = client.get("/deck?flash=error&card=1").text

    assert "Não deu para salvar" in page
    assert "card-failed" in page


def test_card_does_not_send_the_user_straight_to_the_portal(client):
    """Card does not send the user straight to the portal."""
    _login(client)
    body = client.get("/novos").text
    assert "example.com/imovel/1" not in body


def test_gone_listing_is_deactivated_and_flagged(client, monkeypatch):
    """Gone listing is deactivated and flagged."""
    _login(client)
    from imovel.detail import DetailFetchError

    def gone(url: str, _settings, **_kwargs):
        raise DetailFetchError(f"HTTP 410 for {url}", status=410)

    monkeypatch.setattr("imovel.web.detail_routes.fetch_detail", gone)

    body = client.get("/imovel/2/extra").text
    assert "saiu do ar" in body
    assert "Ver no site" not in body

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

    monkeypatch.setattr("imovel.web.detail_routes.fetch_detail", boom)
    response = client.get(f"/imovel/2{suffix}")

    assert response.status_code == 200
    assert "saiu do ar" in response.text
    assert "Ver no site" not in response.text
    with session_scope(client.app.state.settings) as session:
        assert session.get(Listing, 2).is_active is False


def test_deck_renders_before_the_link_check_and_drops_a_dead_page(client, monkeypatch):
    """A 410 must not block the render; it disappears from the next deck load."""
    _login(client)


    events: list[str] = client.body_events
    events.clear()

    def fake_probe(url, _settings, client=None, **_kwargs):
        events.append(f"probe:{url}")
        return 410 if url.endswith("/imovel/2") else 200

    monkeypatch.setattr("imovel.web.listings_routes.probe_status", fake_probe)

    first = client.get("/deck").text
    assert 'data-id="2"' in first  # the response never waits on the portal
    # Message ordering: the probe starts only after the final body message was delivered.
    assert events == ["body-end", "probe:https://example.com/imovel/2"]

    second = client.get("/deck").text
    assert 'data-id="2"' not in second


def test_link_check_discards_a_result_when_the_listing_identity_changed(client, monkeypatch, settings):
    """A restore can reuse the id for another listing; the old URL's result must not apply."""
    import imovel.web as web

    def fake_probe(url, _settings, **_kwargs):
        with session_scope(settings) as session:
            session.get(Listing, 2).url = "https://example.com/imovel/replacement"
        return 410

    monkeypatch.setattr("imovel.web.listings_routes.probe_status", fake_probe)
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

    monkeypatch.setattr("imovel.web.listings_routes.probe_status", fake_probe)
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


    monkeypatch.setattr("imovel.web.listings_routes.probe_status", lambda *a, **k: None)

    body = client.get("/deck").text
    assert 'class="deck-card' in body


def test_undo_appends_an_event_instead_of_deleting(client):
    """Undo keeps the audit trail by appending an event."""
    _login(client)
    client.post("/triagem/1", data={"decision": "no", "mode": "novos"})
    client.post("/triagem/1/undo", data={"mode": "novos"})

    with session_scope(client.app.state.settings) as session:
        events = list(
            session.scalars(
                select(TriageEvent)
                .where(TriageEvent.listing_id == 1)
                .order_by(TriageEvent.id)
            )
        )
    assert [event.decision for event in events] == ["no", "undo_stack"]


def test_undo_with_next_returns_to_the_deck(client):
    """Undo with next returns to the deck."""
    _login(client)
    client.post("/triagem/1", data={"decision": "yes", "next": "/deck"})

    response = client.post("/triagem/1/undo", data={"next": "/deck"}, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/deck"
    # the listing is unseen again, so it is back in the list
    assert 'id="card-1"' in client.get("/novos").text


def test_deck_flash_offers_undo(client):
    """Deck flash offers undo."""
    _login(client)
    page = client.get("/deck?flash=maybe&decided=1").text

    assert "Talvez salvo" in page
    assert "/triagem/1/undo" in page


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
    client.post("/triagem/1", data={"decision": "yes", "next": "/deck"})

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
    assert client.get("/export.csv", follow_redirects=False).status_code == 303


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


def _csrf(client: TestClient) -> str:
    response = client.get("/backup")
    assert response.status_code == 200
    match = re.search(r'name="csrf" value="([^"]+)"', response.text)
    assert match is not None
    return match.group(1)


def test_backup_page_requires_login(client):
    """Backup page requires login."""
    response = client.get("/backup", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_backup_download_returns_a_sqlite_dump(client):
    """Backup download returns a sqlite dump."""
    _login(client)
    token = _csrf(client)
    response = client.post("/backup/download", data={"csrf": token})
    assert response.status_code == 200
    assert response.content.startswith(b"SQLite format 3\x00")
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"


def test_backup_download_rejects_a_missing_csrf(client):
    """Backup download rejects a missing csrf."""
    _login(client)
    response = client.post("/backup/download", data={})
    assert response.status_code == 422


def test_restore_roundtrip_restores_the_previous_state(client, settings):
    """Restore roundtrip restores the previous state."""
    _login(client)
    dump = client.post("/backup/download", data={"csrf": _csrf(client)}).content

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

    token = _csrf(client)
    response = client.post(
        "/backup/restore",
        data={"csrf": token, "password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},  # nosec B105
        files={"file": ("backup.dump", dump, "application/octet-stream")},
        follow_redirects=False,
    )
    assert response.status_code == 303

    with session_scope(settings) as session:
        assert session.scalar(select(Listing).where(Listing.external_id == "after-dump")) is None
    safety = client.app.state.backup.safety_dumps()
    assert len(safety) == 1
    assert safety[0]["name"].startswith("pre-restore-")
    download = client.get(f"/backup/safety/{safety[0]['name']}")
    assert download.status_code == 200
    assert download.content.startswith(b"SQLite format 3\x00")


def test_restore_rejects_a_wrong_password(client):
    """Restore rejects a wrong password."""
    _login(client)
    token = _csrf(client)
    response = client.post(
        "/backup/restore",
        data={"csrf": token, "password": "nope", "confirmation": "RESTAURAR"},  # nosec B105
        files={"file": ("backup.dump", b"not a dump", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "Senha do admin" in response.text


def test_restore_rejects_an_invalid_archive(client):
    """Restore rejects an invalid archive."""
    _login(client)
    token = _csrf(client)
    response = client.post(
        "/backup/restore",
        data={"csrf": token, "password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},  # nosec B105
        files={"file": ("backup.dump", b"not a dump", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "inválido" in response.text


def test_restore_reports_missing_columns_in_an_unversioned_archive(client, tmp_path):
    """Restore reports missing columns in an unversioned archive."""
    archive = tmp_path / "legacy.dump"
    with closing(sqlite3.connect(archive)) as connection:
        connection.execute("CREATE TABLE listing (id INTEGER PRIMARY KEY, source_id VARCHAR(64))")

    _login(client)
    response = client.post(
        "/backup/restore",
        data={"csrf": _csrf(client), "password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},  # nosec B105
        files={"file": (archive.name, archive.read_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "backup com schema antigo" in response.text
    assert "faltam colunas: listing.external_id" in response.text


def test_restore_requires_the_confirmation_word(client):
    """Restore requires the confirmation word."""
    _login(client)
    token = _csrf(client)
    response = client.post(
        "/backup/restore",
        data={"csrf": token, "password": ADMIN_PASSWORD, "confirmation": "sim"},  # nosec B105
        files={"file": ("backup.dump", b"whatever", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "RESTAURAR" in response.text


def test_maintenance_blocks_the_triage_pages(client):
    """Maintenance blocks the triage pages."""
    _login(client)
    client.app.state.backup.maintenance.set()
    try:
        assert client.get("/novos").status_code == 503
        assert client.get("/backup").status_code == 200
    finally:
        client.app.state.backup.maintenance.clear()


def test_backup_can_be_disabled(settings, monkeypatch):
    """Backup can be disabled."""
    monkeypatch.setattr("imovel.web.detail_routes.fetch_detail", lambda *args, **kwargs: None)
    disabled = settings.model_copy(update={"backup_enabled": False})
    app = create_app(disabled, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app) as client:
        _login(client)
        assert client.get("/backup").status_code == 404


def test_allowed_hosts_rejects_unknown_domains(settings):
    """Allowed hosts rejects unknown domains."""
    restricted = settings.model_copy(update={"allowed_hosts": "imoveis.example.com"})
    app = create_app(restricted, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app) as client:
        assert client.get("/login", headers={"host": "imoveis.example.com"}).status_code == 200
        assert client.get("/login", headers={"host": "evil.example"}).status_code == 400


def test_triage_requires_a_csrf_token(client):
    """A logged-in write without the session token is rejected."""
    client.post(
        "/login", data={"username": "admin", "password": ADMIN_PASSWORD}, follow_redirects=False  # nosec B105
    )
    response = client.post("/triagem/1", data={"decision": "yes"})
    assert response.status_code == 400


def test_triage_accepts_the_form_field_token(client):
    """Plain HTML forms (deck/bulk) send the token as a hidden field."""
    _login(client)
    token = client.headers.pop("X-CSRF-Token")
    response = client.post("/triagem/1", data={"decision": "yes", "csrf": token})
    assert response.status_code == 200


def test_triage_rejects_a_wrong_csrf_token(client):
    """Triage rejects a wrong csrf token."""
    _login(client)
    client.headers["X-CSRF-Token"] = "wrong"
    assert client.post("/triagem/1", data={"decision": "yes"}).status_code == 400


def test_login_rejects_non_ascii_credentials_without_crashing(client):
    """Login rejects non ascii credentials without crashing."""
    response = client.post(
        "/login",
        data={"username": "usuário", "password": "x"},  # nosec B105 - test only
    )
    assert response.status_code == 401


def test_admin_login_uses_the_shared_limiter(client):
    """Admin login uses the shared limiter."""
    _admin_csrf(client)
    for _ in range(5):
        response = client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong"},  # nosec B105 - test only
        )
        assert response.status_code == 400
    assert (
        client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong"},  # nosec B105 - test only
        ).status_code
        == 429
    )


def test_baseline_security_headers_are_sent(client):
    """Baseline security headers are sent."""
    response = client.get("/login")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_security_headers_skip_the_admin_csp_but_keep_the_rest(client):
    """Security headers skip the admin csp but keep the rest."""
    response = client.get("/admin/login")
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_detail_uses_a_safe_back_link(client):
    """Detail uses a safe back link."""
    _login(client)
    body = client.get("/imovel/1").text
    assert "javascript:" not in body
    assert "data-back-link" in body


def test_invalid_page_number_is_tolerated(client):
    """Invalid page number is tolerated."""
    _login(client)
    assert client.get("/novos?page=abc").status_code == 200


def test_image_proxy_sets_nosniff_and_bounds_the_width(client):
    """Image proxy sets nosniff and bounds the width."""
    _login(client)
    response = client.get("/img", params={"u": "http://insecure.example.com/a.jpg"})
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert response.headers["cache-control"].startswith("private")

    assert client.get("/img", params={"u": "https://x.example/a.jpg", "w": 0}).status_code == 422
    assert client.get("/img", params={"u": "https://x.example/a.jpg", "w": 99999}).status_code == 422


def test_restore_rejects_a_non_ascii_password_without_crashing(client):
    """Restore rejects a non ascii password without crashing."""
    _login(client)
    token = _csrf(client)
    response = client.post(
        "/backup/restore",
        data={"csrf": token, "password": "senhã", "confirmation": "RESTAURAR"},  # nosec B105
        files={"file": ("backup.dump", b"not a dump", "application/octet-stream")},
    )
    assert response.status_code == 400
    assert "Senha do admin" in response.text


def test_cross_site_origin_is_rejected(client):
    """Cross site origin is rejected."""
    response = client.post(
        "/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
        headers={"origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_cross_site_fetch_metadata_is_rejected(client):
    """Cross site fetch metadata is rejected."""
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
        headers={"sec-fetch-site": "cross-site"},
    )
    assert response.status_code == 403


def test_same_origin_post_is_allowed(client):
    """Same origin post is allowed."""
    response = client.post(
        "/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
        headers={"origin": "http://testserver"},
        follow_redirects=False,
    )
    assert response.status_code == 303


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
        response = local_client.get(
            "/openapi.json", headers={"host": "imoveis.example.com"}
        )
    assert response.status_code == 404


def test_https_sessions_use_the_host_cookie_prefix(settings):
    """Https sessions use the host cookie prefix."""
    secure = settings.model_copy(update={"session_https_only": True})
    app = create_app(secure, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app, base_url="https://testserver") as secure_client:
        response = secure_client.post(
            "/login",
            data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
            follow_redirects=False,
        )
    cookies = response.headers.get_list("set-cookie")
    assert any(cookie.startswith("__Host-session=") for cookie in cookies)
    assert all("secure" in cookie.lower() for cookie in cookies)


def test_unsafe_listing_urls_are_never_rendered_as_links(client, settings):
    """A legacy/admin-entered javascript: URL must not become a clickable same-origin script."""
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
    detail = client.get(f"/imovel/{listing_id}").text
    deck = client.get("/deck").text

    assert "javascript:" not in detail
    assert 'id="detail-link"' not in detail
    assert "Ver no site" not in detail
    assert "javascript:" not in deck
    assert 'data-external="#"' in deck


def test_htmx_mode_is_html_escaped(client):
    """Htmx mode is html escaped."""
    _login(client)
    response = client.post(
        "/triagem/1",
        data={"decision": "yes", "mode": '"><script>alert(1)</script>'},
    )
    assert response.status_code == 200
    assert "<script>" not in response.text


def test_a_cookie_signed_with_another_key_is_rejected(client):
    """A cookie signed with another key is rejected."""
    import json
    from base64 import b64encode

    from itsdangerous import TimestampSigner

    data = b64encode(json.dumps({"authenticated": True}).encode())
    forged = TimestampSigner(OTHER_SECRET).sign(data).decode()
    response = client.get(
        "/novos", headers={"cookie": f"session={forged}"}, follow_redirects=False
    )
    assert response.status_code == 303


def test_host_prefixed_session_is_shared_by_web_and_admin(settings):
    """Host prefixed session is shared by web and admin."""
    secure = settings.model_copy(update={"session_https_only": True})
    app = create_app(secure, bootstrap_admin=(ADMIN_USER, ADMIN_PASSWORD))
    with TestClient(app, base_url="https://testserver") as secure_client:
        _admin_csrf(secure_client)
        response = secure_client.post(
            "/admin/login",
            data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert secure_client.get("/admin/").status_code == 200
        assert secure_client.get("/novos").status_code == 200


def test_null_origin_from_a_same_origin_form_is_allowed(client):
    """Chromium sends Origin: null with some referrer policies; Fetch Metadata disambiguates."""
    response = client.post(
        "/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
        headers={"origin": "null", "sec-fetch-site": "same-origin"},
        follow_redirects=False,
    )
    assert response.status_code == 303


def test_null_origin_without_fetch_metadata_is_rejected(client):
    """Null origin without fetch metadata is rejected."""
    response = client.post(
        "/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
        headers={"origin": "null"},
    )
    assert response.status_code == 403


def test_bulk_apply_refuses_above_the_cap(client, monkeypatch):
    """Bulk apply refuses above the cap."""
    monkeypatch.setattr("imovel.web.triage_routes.MAX_BULK", 1)
    _login(client)
    response = client.post(
        "/triagem/lote/aplicar", data={"decision": "no", "next": "/novos"}
    )
    assert response.status_code == 400
    assert "refine os filtros" in response.text


def test_oversized_form_is_rejected(client):
    """Oversized form is rejected."""
    response = client.post(
        "/login",
        content=b"x" * (128 * 1024 + 1),
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 413


def test_admin_login_requires_a_csrf_token(client):
    """Admin login requires a csrf token."""
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
    )
    assert response.status_code == 403


def test_admin_login_rejects_a_wrong_csrf_token(client):
    """Admin login rejects a wrong csrf token."""
    _admin_csrf(client)
    client.headers["X-CSRF-Token"] = "wrong"
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
    )
    assert response.status_code == 403


def test_admin_page_injects_the_csrf_token(client):
    """Admin page injects the csrf token."""
    response = client.get("/admin/login")
    assert 'name="admin-csrf-token"' in response.text
    assert "admin-csrf-token" in response.text
    assert any("admin_csrf=" in cookie for cookie in response.headers.get_list("set-cookie"))


def test_oversized_chunked_form_is_rejected(client):
    """Oversized chunked form is rejected."""
    def chunks():
        for _ in range(130):
            yield b"x" * 1024

    response = client.post(
        "/login",
        content=chunks(),
        headers={"content-type": "application/x-www-form-urlencoded"},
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
    client.post("/logout", follow_redirects=False)

    client.headers["cookie"] = (
        "session="
        + _forged_session(
            {
                "authenticated": True,
                "epoch": old_epoch,
                "last_seen": __import__("time").time(),
            }
        )
    )
    response = client.get("/novos", follow_redirects=False)
    assert response.status_code == 303


def test_an_idle_session_is_rejected(client):
    """An idle session is rejected."""
    epoch = client.app.state.session_epoch.current()
    client.headers["cookie"] = (
        "session="
        + _forged_session(
            {
                "authenticated": True,
                "epoch": epoch,
                "last_seen": __import__("time").time() - 13 * 3600,
            }
        )
    )
    response = client.get("/novos", follow_redirects=False)
    assert response.status_code == 303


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
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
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
    now = __import__("time").time()
    client.headers["cookie"] = (
        "session="
        + _forged_session(
            {
                "authenticated": True,
                "epoch": epoch,
                "issued_at": now - 8 * 24 * 3600,
                "last_seen": now,
            }
        )
    )
    response = client.get("/novos", follow_redirects=False)
    assert response.status_code == 303


def test_a_legacy_cookie_without_an_epoch_is_rejected(client):
    """A legacy cookie without an epoch is rejected."""
    client.headers["cookie"] = "session=" + _forged_session({"authenticated": True})
    response = client.get("/novos", follow_redirects=False)
    assert response.status_code == 303


def test_admin_login_failure_injects_the_csrf_token(client):
    """Admin login failure injects the csrf token."""
    _admin_csrf(client)
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": "wrong"},  # nosec B105 - test only
    )
    assert response.status_code == 400
    assert 'name="admin-csrf-token"' in response.text


def test_admin_multipart_csrf_is_accepted_from_the_query_string(client):
    """Admin multipart csrf is accepted from the query string."""
    _admin_csrf(client)
    client.post(
        "/admin/login",
        data={"username": "admin", "password": ADMIN_PASSWORD},  # nosec B105 - test only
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
    client.post("/logout", follow_redirects=False)

    client.headers["cookie"] = f"session={copied}"
    response = client.get(
        "/img",
        params={"u": "http://insecure.example.com/a.jpg"},
        follow_redirects=False,
    )
    assert response.status_code == 403


def test_bulk_preview_refuses_above_the_cap(client, monkeypatch):
    """Bulk preview refuses above the cap."""
    monkeypatch.setattr("imovel.web.triage_routes.MAX_BULK", 1)
    _login(client)
    response = client.post(
        "/triagem/lote/preview", data={"decision": "no", "next": "/novos"}
    )
    assert response.status_code == 200
    assert "refine os filtros" in response.text
    assert 'action="/triagem/lote/aplicar"' not in response.text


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
    for path in ("/novos", "/deck", "/export.csv", "/export.json"):
        assert client.get(f"{path}?{query}").status_code == 200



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
    """Bedroom minimum remains active in export and links."""
    _login(client)
    with session_scope(settings) as session:
        session.get(Listing, 1).bedrooms = 100

    for threshold in (4, 21, 100, 101, 9223372036854775808):
        response = client.get(f"/novos?quartos={threshold}")
        assert response.status_code == 200
        assert ('id="card-1"' in response.text) == (threshold <= 100)
        expected = min(threshold, 101)
        assert f"quartos={expected}" in response.text
        export = client.get(f"/export.json?quartos={threshold}")
        assert export.status_code == 200
        assert ("Casa no Centro" in export.text) == (threshold <= 100)
        assert "Apartamento no Claret" not in export.text


def test_list_stops_requesting_more_pages_at_the_limit(client, monkeypatch):

    """List stops requesting more pages at the limit."""
    _login(client)
    # Simulate the query reporting more matches on every page.
    monkeypatch.setattr("imovel.web.listings_routes.MAX_PAGE", 2)

    def fetch_cards(_session, _filters, *, mode, page, sort, with_total, settings=None):
        requested_pages.append(page)
        return [], True, None

    requested_pages = []
    monkeypatch.setattr("imovel.web.listings_routes.fetch_cards", fetch_cards)
    for page, expected in ((1, 2), (2, None), (3, None)):
        response = client.get(f"/novos?page={page}", headers={"HX-Request": "true"})
        assert response.status_code == 200
        sentinel = LexborHTMLParser(response.text).css_first('[hx-trigger="revealed"]')
        if expected is None:
            assert sentinel is None
        else:
            assert sentinel is not None
            assert sentinel.attributes["hx-get"] == f"/novos?sort=recent&page={expected}"
    assert requested_pages == [1, 2, 2]


def test_next_url_keeps_the_active_sort(client, monkeypatch):
    """Changing sort and scrolling must not fall back to the default order."""

    _login(client)

    def fetch_cards(_session, _filters, *, mode, page, sort, with_total, settings=None):
        return [], True, 0

    monkeypatch.setattr("imovel.web.listings_routes.fetch_cards", fetch_cards)
    response = client.get("/novos?sort=price", headers={"HX-Request": "true"})
    sentinel = LexborHTMLParser(response.text).css_first('[hx-trigger="revealed"]')

    assert sentinel is not None
    assert sentinel.attributes["hx-get"] == "/novos?sort=price&page=2"


def test_filter_form_keeps_the_active_sort(client):
    """Filter form keeps the active sort."""
    _login(client)

    body = client.get("/novos?sort=ppm2").text

    assert '<input type="hidden" name="sort" value="ppm2">' in body


def test_descartados_honours_the_sort_parameter(client):
    """Descartados honours the sort parameter."""
    _login(client)

    body = client.get("/descartados?sort=price").text

    assert 'class="sort-link active">preço' in body


def test_price_order_has_an_id_tie_breaker():
    """Price order has an id tie breaker."""
    from sqlalchemy.dialects import postgresql

    from imovel.web.queries import _order

    sql = str(_order(select(Listing), "price").compile(dialect=postgresql.dialect()))

    assert "ORDER BY listing.price ASC NULLS LAST, listing.id DESC" in sql


def test_restore_password_is_rate_limited(client):
    """Restore password is rate limited."""
    _login(client)
    token = _csrf(client)
    for _ in range(5):
        response = client.post(
            "/backup/restore",
            data={"csrf": token, "password": "nope", "confirmation": "RESTAURAR"},  # nosec B105
            files={"file": ("backup.dump", b"x", "application/octet-stream")},
        )
        assert response.status_code == 400

    response = client.post(
        "/backup/restore",
        data={"csrf": token, "password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": ("backup.dump", b"x", "application/octet-stream")},
    )
    assert response.status_code == 429


def test_restore_reports_backup_busy_as_conflict(client, monkeypatch):
    """Restore reports backup busy as conflict."""
    from imovel.backup import BackupBusy

    _login(client)
    token = _csrf(client)

    def busy(_self, _path):
        raise BackupBusy("em andamento")

    monkeypatch.setattr("imovel.backup.BackupManager.restore", busy)
    response = client.post(
        "/backup/restore",
        data={"csrf": token, "password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        files={"file": ("backup.dump", b"SQLite format 3\x00", "application/octet-stream")},
    )

    assert response.status_code == 409


def test_deck_ignores_a_non_numeric_decided_id(client):
    """Deck ignores a non numeric decided id."""
    _login(client)

    body = client.get("/deck?flash=yes&decided=abc").text

    assert "/triagem/abc/undo" not in body


def test_undo_restores_the_previous_decision(client):
    """Undo restores the previous decision."""
    _login(client)
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})
    client.post("/triagem/1", data={"decision": "no", "mode": "novos"})

    restored = client.post("/triagem/1/undo", data={"mode": "yes"})
    assert 'hx-swap-oob="afterbegin:#cards"' in restored.text
    assert 'id="card-1"' in restored.text

    with session_scope(client.app.state.settings) as session:
        row = session.get(Triage, 1)
        assert row.seen is True
        assert row.interested == "yes"


def test_undo_outside_novos_removes_the_card(client):
    """Undo outside novos removes the card."""
    _login(client)
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})

    response = client.post("/triagem/1/undo", data={"mode": "yes"})

    assert 'hx-swap-oob="afterbegin:#cards"' not in response.text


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

    body = client.get("/interessados").text

    assert 'id="card-1"' in body
    assert "fora do ar" in body


def test_detail_shows_the_local_description_immediately(client, settings):
    """Detail shows the local description immediately."""
    _login(client)
    with session_scope(settings) as session:
        session.get(Listing, 1).description = "Descrição local disponível"

    body = client.get("/imovel/1").text

    assert "Descrição local disponível" in body


def test_login_page_hides_the_authenticated_chrome(client):
    """Login page hides the authenticated chrome."""
    body = client.get("/login").text

    assert 'class="tabbar"' not in body
    assert "sair" not in body


def test_novos_marks_the_active_tab(client):
    """Novos marks the active tab."""
    _login(client)

    body = client.get("/novos").text

    assert 'aria-current="page"' in body
    assert 'href="/descartados"' in body


def test_maintenance_guard_allows_login_and_keeps_readyz_json(client):
    """Maintenance guard allows login and keeps readyz json."""
    client.app.state.backup.maintenance.set()

    assert client.get("/login").status_code == 200
    assert client.post("/login").status_code == 503
    ready = client.get("/readyz")
    assert ready.status_code == 503
    assert ready.json()["reason"].startswith("backup")
    assert client.get("/novos").status_code == 503


def test_deck_buttons_have_the_btn_class(client):
    """Deck buttons have the btn class."""
    _login(client)

    body = client.get("/deck").text

    assert 'class="btn no"' in body
    assert 'class="btn maybe"' in body
    assert 'class="btn yes"' in body


def test_deck_css_uses_nth_of_type_and_allows_vertical_swipes():
    """Deck css uses nth of type and allows vertical swipes."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "src/imovel/web/static/deck.css").read_text()
    assert ".deck-card:nth-of-type(2)" in css
    assert ".deck-card:nth-of-type(3)" in css
    assert "touch-action: none;" in css


def test_recent_pagination_uses_a_keyset_cursor(client, monkeypatch, settings):
    """Recent pagination uses a keyset cursor."""
    from imovel.web.queries import card_payload

    _login(client)
    with session_scope(settings) as session:
        card = card_payload(session.get(Listing, 1), None, 1)

    def fetch_cards(_session, _filters, *, mode, page, sort, with_total, settings=None, before_id=None):
        return [card], True, 1

    monkeypatch.setattr("imovel.web.listings_routes.fetch_cards", fetch_cards)
    response = client.get("/novos?sort=recent", headers={"HX-Request": "true"})
    sentinel = LexborHTMLParser(response.text).css_first('[hx-trigger="revealed"]')

    assert sentinel is not None
    assert sentinel.attributes["hx-get"] == f"/novos?sort=recent&cursor={card['first_seen_at'].isoformat()}:1"


def test_price_pagination_uses_a_keyset_cursor(client, monkeypatch, settings):
    """Price pagination uses a keyset cursor."""
    from imovel.web.queries import card_payload

    _login(client)
    with session_scope(settings) as session:
        card = card_payload(session.get(Listing, 1), None, 1)

    def fetch_cards(
        _session,
        _filters,
        *,
        mode,
        page,
        sort,
        with_total,
        **kwargs,
    ):
        return [card], True, 1

    monkeypatch.setattr("imovel.web.listings_routes.fetch_cards", fetch_cards)
    response = client.get("/novos?sort=price", headers={"HX-Request": "true"})
    sentinel = LexborHTMLParser(response.text).css_first('[hx-trigger="revealed"]')

    assert sentinel is not None
    assert f"cursor={card['price']}:1" in sentinel.attributes["hx-get"]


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
    preview = client.post(
        "/triagem/lote/preview", data={"decision": "no", "q": ""}
    )
    match = re.search(r'name="token" value="([^"]+)"', preview.text)
    assert match is not None

    response = client.post(
        "/triagem/lote/aplicar",
        data={"decision": "no", "q": "", "token": secrets.token_hex(8)},
    )

    assert response.status_code == 409
    with session_scope(client.app.state.settings) as session:
        assert session.scalar(
            select(func.count()).select_from(TriageEvent).where(TriageEvent.decision == "no")
        ) == 0


def test_safety_dump_can_be_restored_without_downloading(client):
    """Safety dump can be restored without downloading."""
    _login(client)
    token = _csrf(client)
    manager = client.app.state.backup
    path = manager._safety_path()
    manager.dump(path)

    response = client.post(
        f"/backup/safety/{path.name}/restore",
        data={"csrf": token, "password": ADMIN_PASSWORD, "confirmation": "RESTAURAR"},
        follow_redirects=False,
    )

    assert response.status_code == 303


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


def test_repeated_undo_updates_detail_buttons(client):
    """Repeated undo updates detail buttons."""
    _login(client)
    for decision in ("yes", "no", "maybe"):
        saved = client.post("/triagem/1", data={"mode": "detail", "decision": decision})
        pressed = LexborHTMLParser(saved.text).css('#triage-buttons [aria-pressed="true"]')
        assert [button.attributes["data-decision"] for button in pressed] == [decision]
        undone = client.post("/triagem/1/undo", data={"mode": "detail"})
        assert len(LexborHTMLParser(undone.text).css('#triage-buttons [aria-pressed="false"]')) == 3
    assert 'id="card-1"' in client.get("/novos").text


def test_invalid_safety_dump_is_rejected_before_replacement(client):
    """Invalid safety dump is rejected before replacement."""
    _login(client)
    manager = client.app.state.backup
    path = manager._safety_path()
    path.write_bytes(b"invalid archive")
    response = client.post(f"/backup/safety/{path.name}/restore", data={
        "csrf": _csrf(client), "password": ADMIN_PASSWORD, "confirmation": "RESTAURAR",
    })
    assert "arquivo inválido" in response.text
    assert len(manager.safety_dumps()) == 1
    assert 'id="card-1"' in client.get("/novos").text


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
        session.add(Listing(source_id="agency", external_id="third", url="https://example.com/3",
                            first_seen_at=now, price=100040, area_total=100))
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
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})
    client.post("/triagem/1", data={"decision": "yes", "mode": "novos"})
    client.post("/triagem/1/undo", data={"mode": "novos"})
    prune(client.app.state.settings, keep_events=2)

    client.post("/triagem/1", data={"decision": "no", "mode": "novos"})
    client.post("/triagem/1/undo", data={"mode": "novos"})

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
    client.post("/triagem/1", data={"decision": "maybe", "mode": "novos"})
    client.post("/triagem/1/undo", data={"mode": "novos"})

    with session_scope(settings) as session:
        row = session.get(Triage, 1)
        assert row.seen is False
        assert row.interested is None
