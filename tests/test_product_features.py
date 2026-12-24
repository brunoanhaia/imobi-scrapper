"""Contract tests for the product-improvement features."""

from __future__ import annotations

import json
import secrets
from datetime import timedelta
from decimal import Decimal

import httpx2
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from imovel.config import Settings
from imovel.db import create_all, session_scope
from imovel.digest import build as build_digest
from imovel.digest import run as run_digest
from imovel.health import source_health
from imovel.imaging import ImageProxy
from imovel.insights import build as build_insights
from imovel.insights import price_drops
from imovel.market import medians
from imovel.models import DigestRun, Listing, PriceHistory, Run, Source, Triage, utcnow
from imovel.notifications import telegram
from imovel.querying import Filters, _apply_filters, effective_group_key
from imovel.server import create_app

ADMIN_PASSWORD = secrets.token_urlsafe(18)


def _settings(settings: Settings) -> Settings:
    settings.admin_secret_key = "x" * 32
    settings.settings_encryption_key = Fernet.generate_key().decode()
    settings.digest_enabled = True
    return settings


def _listing(session, *, external_id="1", **overrides) -> Listing:
    data = {
        "source_id": "agency",
        "external_id": external_id,
        "url": f"https://example.com/imovel/{external_id}",
        "title": "Casa no Centro",
        "property_type": "house",
        "neighborhood": "Centro",
        "price": Decimal("400000"),
        "area_usable": Decimal("100"),
        "bedrooms": 3,
        "photos": ["https://cdn.example.com/a.jpg"],
        "photo_large": "https://cdn.example.com/a.jpg",
        "is_active": True,
    }
    data.update(overrides)
    listing = Listing(**data)
    session.add(listing)
    session.flush()
    return listing


def _source(session, source_id="agency") -> None:
    if session.get(Source, source_id) is None:
        session.add(
            Source(
                id=source_id,
                name="Agência",
                type="json_ld",
                config={"host": "https://example.com"},
                enabled=True,
            )
        )
        session.flush()


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings, bootstrap_admin=("admin", ADMIN_PASSWORD)))


def _login(client: TestClient) -> str:
    client.headers["X-CSRF-Token"] = client.get("/api/session").json()["csrf"]
    response = client.post(
        "/api/login",
        json={"username": "admin", "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    csrf = response.json()["csrf"]
    client.headers["X-CSRF-Token"] = csrf
    return csrf


def _csrf(client: TestClient) -> str:
    response = client.get("/api/session")
    assert response.status_code == 200
    token = response.json()["csrf"]
    client.headers["X-CSRF-Token"] = token
    return token


def test_new_drop_and_complete_filters(session, settings):
    _source(session)
    fresh = _listing(session, external_id="1", first_seen_at=utcnow())
    _listing(
        session,
        external_id="2",
        first_seen_at=utcnow() - timedelta(days=10),
        photo_large=None,
        photos=[],
    )
    session.add(
        PriceHistory(
            listing_id=fresh.id,
            price=Decimal("500000"),
            seen_at=utcnow() - timedelta(days=2),
        )
    )
    session.add(
        PriceHistory(
            listing_id=fresh.id,
            price=Decimal("450000"),
            seen_at=utcnow(),
        )
    )
    session.flush()

    statement = _apply_filters(
        select(Listing),
        Filters(q="Centro", new_only=True, has_drop=True, complete_only=True),
    )
    assert [row.id for row in session.scalars(statement)] == [fresh.id]


def test_complete_filter_requires_bedrooms(session):
    _source(session)
    complete = _listing(session)
    _listing(session, external_id="no-bedrooms", bedrooms=None)
    query = _apply_filters(select(Listing), Filters(complete_only=True))
    assert list(session.scalars(query)) == [complete]


def test_status_page_requires_auth(settings):
    settings = _settings(settings)
    create_all(settings)
    with _client(settings) as client:
        assert client.get("/api/status").status_code == 401
        _login(client)
        body = client.get("/api/status").json()
        assert "sources" in body
        assert "image_stats" in body


def test_insights_detect_new_drop_and_missing(session, settings):
    _source(session)
    listing = _listing(session, first_seen_at=utcnow(), last_seen_at=utcnow())
    session.add(
        PriceHistory(
            listing_id=listing.id,
            price=Decimal("500000"),
            seen_at=utcnow() - timedelta(days=2),
        )
    )
    session.add(PriceHistory(listing_id=listing.id, price=Decimal("450000"), seen_at=utcnow()))
    session.flush()

    drops = price_drops(session, [listing.id])
    insights = build_insights([listing], settings, drops)[listing.id]

    assert drops[listing.id] == (Decimal("500000"), Decimal("450000"))
    assert insights.is_new is True
    assert insights.price_drop == Decimal("50000")
    assert insights.is_stale is False


def test_market_median_requires_minimum_sample(session, settings):
    settings.market_min_sample = 5
    _source(session)
    for index in range(4):
        _listing(
            session,
            external_id=str(index),
            price=Decimal("400000"),
            area_usable=Decimal("100"),
        )
    assert medians(session, {"Centro"}, settings) == {}

    _listing(session, external_id="4", price=Decimal("600000"), area_usable=Decimal("100"))
    values = medians(session, {"Centro"}, settings)
    assert values["Centro"] == Decimal("4000")


def test_source_health_marks_failed_and_missing(session, settings):
    _source(session, "agency")
    session.add(
        Run(
            source_id="agency",
            status="failed",
            started_at=utcnow(),
            finished_at=utcnow(),
            error="boom",
        )
    )
    session.flush()
    rows = {row["id"]: row for row in source_health(session, settings)}
    assert rows["agency"]["verdict"] == "degraded"

    session.add(Run(source_id="agency", status="ok", started_at=utcnow()))
    session.add(Run(source_id="other", status="ok", started_at=utcnow(), finished_at=utcnow()))
    _source(session, "other")
    session.flush()
    rows = {row["id"]: row for row in source_health(session, settings)}
    assert rows["other"]["verdict"] == "ok"
    assert rows["agency"]["verdict"] == "degraded"


def test_telegram_save_encrypts_and_tests(session, settings):
    settings = _settings(settings)
    token = "123456789:" + "a" * 35
    telegram.save(session, settings, enabled=True, chat_id="-100123", token=token, hour=8)
    row = telegram.get_row(session)
    assert row.telegram_token_ciphertext != token
    assert row.telegram_token_hint.endswith(token[-4:])
    assert telegram.effective(session, settings).token == token

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == "api.telegram.org"
        return httpx2.Response(200, json={"ok": True})

    telegram.test(session, settings, transport=httpx2.MockTransport(handler))
    assert telegram.get_row(session).last_test_ok is True


def test_telegram_screen_never_renders_token(settings):
    settings = _settings(settings)
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        _listing(db)
        token = "123456789:" + "b" * 35
        telegram.save(db, settings, enabled=True, chat_id="-100123", token=token, hour=8)

    with _client(settings) as client:
        _login(client)
        response = client.get("/api/settings/telegram")
        body = response.text
        assert token not in body
        assert "…" in body
        disabled = client.post("/api/settings/telegram/disable", json={})
        assert disabled.status_code == 200
        assert disabled.json()["enabled"] is False
    with session_scope(settings) as db:
        assert telegram.get_row(db).telegram_enabled is False


def test_telegram_screen_saves_encrypts_and_tests(settings, monkeypatch):
    settings = _settings(settings)
    create_all(settings)
    token = "123456789:" + "c" * 35
    sent: list[str] = []
    monkeypatch.setattr(
        telegram, "send_message", lambda _token, _chat, text, _transport=None: sent.append(text)
    )
    with _client(settings) as client:
        _login(client)
        saved = client.put(
            "/api/settings/telegram",
            json={
                "enabled": True,
                "chat_id": "-100123",
                "token": token,
                "hour": 0,
            },
        )
        assert saved.status_code == 200
        assert saved.json()["message"] == "Configuração salva."
        assert saved.json()["hour"] == 0
        tested = client.post("/api/settings/telegram/test", json={})
        assert tested.status_code == 200
        assert tested.json()["message"] == "Teste enviado."
        settings.digest_enabled = False
        failed = client.post("/api/settings/telegram/test", json={})
        assert failed.status_code == 400
        assert "desativado no ambiente" in failed.json()["detail"]
        refreshed = client.get("/api/settings/telegram").json()
        assert "falhou" in refreshed["last_test"]
    assert len(sent) == 1
    with session_scope(settings) as db:
        row = telegram.get_row(db)
        assert row.telegram_token_ciphertext != token
        assert row.telegram_enabled is True
        assert row.digest_hour == 0


def test_saved_filter_crud_and_default(settings):
    settings = _settings(settings)
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        _listing(db)
    with _client(settings) as client:
        _login(client)
        response = client.post(
            "/api/saved-filters",
            json={"name": "Centro", "query": "bairro=Centro", "is_default": True},
        )
        assert response.status_code == 200
        assert response.json()["name"] == "Centro"
        payload = client.get("/api/listings", params={"mode": "novos"}).json()
        assert payload["applied_default"] is True
        assert payload["query"] == "bairro=Centro"
        assert payload["filters"]["neighborhoods"] == ["Centro"]
        assert any(item["name"] == "Centro" and item["is_default"] for item in payload["saved_filters"])
        with session_scope(settings) as db:
            _listing(db, external_id="2", neighborhood="Outro", group_key="outro")
        cleared = client.get("/api/listings", params={"mode": "novos", "limpar": "1"}).json()
        assert cleared["applied_default"] is False
        assert {card["neighborhood"] for card in cleared["cards"]} == {"Centro", "Outro"}
    with _client(settings) as anonymous:
        assert anonymous.get("/api/listings").status_code == 401


def test_note_route_persists_and_renders(settings):
    settings = _settings(settings)
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        listing = _listing(db)
        listing_id = listing.id
    with _client(settings) as client:
        _login(client)
        response = client.put(
            f"/api/listings/{listing.id}/notes",
            json={"notes": "pedir desconto"},
        )
        assert response.status_code == 200
        detail = client.get(f"/api/listings/{listing_id}").json()
        assert detail["triage"]["notes"] == "pedir desconto"
        restored = client.post(f"/api/listings/{listing_id}/undo", json={})
        assert restored.status_code == 200
        assert restored.json()["card"]["notes"] == "pedir desconto"
    with session_scope(settings) as db:
        assert db.get(Triage, listing_id).notes == "pedir desconto"


def test_bulk_apply_and_undo(settings):
    settings = _settings(settings)
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        listing = _listing(db)
        listing_id = listing.id
    with _client(settings) as client:
        _login(client)
        data = {"decision": "yes", "q": ""}
        missing = client.post("/api/bulk/apply", json={**data, "token": secrets.token_hex(8)})
        assert missing.status_code == 409
        response = client.post(
            "/api/bulk/apply",
            json={**data, "token": missing.json()["token"]},
        )
        assert response.status_code == 200
        batch = response.json()["batch_id"]
        assert client.get("/api/listings", params={"mode": "novos"}).status_code == 200
        client.put(
            f"/api/listings/{listing_id}/notes",
            json={"notes": "rever depois"},
        )
        undo = client.post(f"/api/bulk/{batch}/undo", json={})
        assert undo.status_code == 200
        assert undo.json()["reverted"] == 1
    with session_scope(settings) as db:
        row = db.get(Triage, listing_id)
        assert row is not None
        assert row.seen is False
        assert row.interested is None
        assert row.notes == "rever depois"


def test_group_override_changes_effective_key(settings, monkeypatch):
    monkeypatch.setattr("imovel.api.detail._ensure_detail", lambda *_: False)
    settings = _settings(settings)
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        first = _listing(db, external_id="1", group_key="grupo-1")
        second = _listing(db, external_id="2", group_key="grupo-1")
        first.group_key_override = second.group_key_override = f"manual:{first.id}"
        third = _listing(db, external_id="3", group_key="grupo-2", title="Casa na Colina")
        first_id, second_id, third_id = first.id, second.id, third.id
    with _client(settings) as client:
        _login(client)
        response = client.post(f"/api/listings/{first_id}/split", json={})
        assert response.status_code == 200
        url = f"/api/listings/{first_id}/extra"
        detail = client.get(url).json()
        assert detail["listing"]["group_key_override"]
        assert detail["listing"]["group_key_override"] != f"manual:{first_id}"
        results = client.get(url, params={"buscar": "Colina"}).json()
        assert third_id in [target["id"] for target in results["merge_targets"]]
        with session_scope(settings) as db:
            assert db.get(Listing, first_id).group_key == "grupo-1"
            assert db.get(Listing, first_id).group_key_override != f"manual:{first_id}"
            assert db.get(Listing, second_id).group_key_override == f"manual:{first_id}"
        merged = client.post(f"/api/listings/{first_id}/merge", json={"target_id": third_id})
        assert merged.status_code == 200
    with session_scope(settings) as db:
        assert db.get(Listing, first_id).group_key_override == "grupo-2"
        keys = db.scalars(select(effective_group_key()).where(Listing.id.in_([first_id, second_id]))).all()
        assert len(set(keys)) == 2


def test_digest_build_and_disabled_run(settings):
    settings = _settings(settings)
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        _listing(db, first_seen_at=utcnow())
        text, payload_hash = build_digest(db, settings)
    assert "Novos imóveis" in text
    assert len(payload_hash) == 64

    settings.telegram_bot_token = ""  # nosec B105 - empty test value
    settings.telegram_chat_id = ""
    with session_scope(settings) as db:
        telegram.get_row(db).telegram_enabled = False
    result = run_digest(settings)
    assert result["status"] == "disabled"


def test_digest_covers_listings_inserted_after_build_query(settings, monkeypatch):
    settings = _settings(settings)
    settings.allowed_hosts = "app.example.com"
    settings.telegram_bot_token = "123456789:" + "t" * 35
    settings.telegram_chat_id = "-100123"
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        _listing(db, title="Já coletado")
        telegram.get_row(db).telegram_enabled = True

    def build_with_late_listing(db, settings, since):
        result = build_digest(db, settings, since)
        _listing(db, external_id="late", neighborhood="Bairro novo")
        return result

    with monkeypatch.context() as context:
        context.setattr("imovel.digest.build", build_with_late_listing)
        transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json={"ok": True}))
        result = run_digest(settings, force=True, transport=transport)
    assert result["status"] == "sent"
    assert "Bairro novo" not in result["text"]
    with session_scope(settings) as db:
        last = db.scalar(select(DigestRun).where(DigestRun.status == "sent"))
        late = db.scalar(select(Listing).where(Listing.external_id == "late"))
        assert last.sent_at <= late.first_seen_at
        late_id = late.id
    preview = run_digest(settings, dry_run=True)
    assert preview["status"] == "dry-run"
    assert f"https://app.example.com/imovel/{late_id}" in preview["text"]


def test_digest_fails_when_second_telegram_chunk_is_rejected(settings):
    settings = _settings(settings)
    settings.telegram_bot_token = "123456789:" + "t" * 35
    settings.telegram_chat_id = "-100123"
    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        for i in range(15):
            _listing(
                db,
                external_id=str(i),
                title="Casa " + "x" * 300,
                neighborhood="Bairro " + "y" * 300,
            )
        telegram.get_row(db).telegram_enabled = True
        expected, _ = build_digest(db, settings)
    chunks = []

    def handler(request):
        chunks.append(json.loads(request.content)["text"])
        return httpx2.Response(200, json={"ok": len(chunks) == 1})

    result = run_digest(settings, force=True, transport=httpx2.MockTransport(handler))
    assert result["status"] == "failed"
    assert len(chunks) == 2
    assert all(0 < len(chunk) <= 4096 for chunk in chunks)
    assert "".join(chunks).split("\n", 1)[1] == expected.split("\n", 1)[1]
    with session_scope(settings) as db:
        last = db.scalar(select(DigestRun))
        assert last.status == "failed"
        assert last.sent_at is None


def test_image_proxy_clears_misses_and_reports_stats(tmp_path, settings):
    settings.images_clear_misses_on_start = False
    proxy = ImageProxy(settings, cache_dir=tmp_path / "cache")
    try:
        (tmp_path / "cache" / "abc.miss").write_text("{}", encoding="utf-8")
        assert proxy.clear_misses() == 1
        stats = proxy.stats()
        assert stats["misses"] == 0
        assert "success" in stats
    finally:
        proxy.close()


def test_check_images_resolves_legacy_photos(settings, monkeypatch):
    from typer.testing import CliRunner

    from imovel import cli

    create_all(settings)
    with session_scope(settings) as db:
        _source(db)
        photos = ["/relative.jpg", "http://cdn.example.com/old.jpg", "https://cdn.example.com/new.jpg"]
        for i, url in enumerate(photos):
            _listing(db, external_id=str(i), photos=[url])

    seen = []
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(ImageProxy, "fetch", lambda self, url, width: seen.append(url))
    result = CliRunner().invoke(cli.app, ["check-images"])
    assert result.exit_code == 0
    assert "ok=3 failed=0" in result.stdout
    assert set(seen) == {
        "https://example.com/relative.jpg",
        "https://cdn.example.com/old.jpg",
        "https://cdn.example.com/new.jpg",
    }
