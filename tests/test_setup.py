"""First-run setup screen and administrator account."""

from __future__ import annotations

import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from imovel.admin_account import admin_configured
from imovel.config import Settings
from imovel.server import create_app

PASSWORD = secrets.token_urlsafe(18)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'setup.db'}",
        rate_limit_seconds=0.0,
        state_dir=str(tmp_path),
        backup_dir=str(tmp_path / "backups"),
        admin_secret_key=secrets.token_urlsafe(16),
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _setup_post(client: TestClient, **overrides: str):
    session = client.get("/api/session").json()
    client.headers["X-CSRF-Token"] = session["csrf"]
    data = {
        "username": "admin",
        "password": PASSWORD,
        "confirmation": PASSWORD,
        "token": client.app.state.setup_token,
    }
    data.update(overrides)
    return client.post("/api/setup", json=data)


def test_setup_is_required_before_login(client):
    response = client.get("/novos", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/setup"

    assert client.get("/healthz").status_code == 200
    page = client.get("/setup")
    assert page.status_code == 200
    assert '<div id="root">' in page.text
    assert client.get("/api/session").json()["configured"] is False


def test_stale_marker_does_not_hide_the_setup_screen(settings):
    marker = Path(settings.state_dir) / "admin_configured"
    marker.write_text("1\n", encoding="utf-8")

    with TestClient(create_app(settings)) as test_client:
        response = test_client.get("/novos", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/setup"
    assert not marker.exists()


def test_setup_creates_the_admin_and_removes_the_token(client, settings):
    response = _setup_post(client)

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert admin_configured(settings) is True
    assert not (Path(settings.state_dir) / "setup_token").exists()
    session = client.get("/api/session")
    assert session.json()["configured"] is True

    client.headers["X-CSRF-Token"] = session.json()["csrf"]
    login = client.post(
        "/api/login",
        json={"username": "admin", "password": PASSWORD},
    )
    assert login.status_code == 200
    assert login.json()["authenticated"] is True
    assert client.get("/api/listings").status_code == 200


def test_setup_rejects_a_wrong_token(client, settings):
    response = _setup_post(client, token=secrets.token_urlsafe(12))

    assert response.status_code == 400
    assert "Token de configuração inválido" in response.json()["detail"]
    assert admin_configured(settings) is False


def test_setup_rejects_a_weak_password(client, settings):
    response = _setup_post(client, password="x" * 8, confirmation="x" * 8)

    assert response.status_code == 400
    assert "pelo menos" in response.json()["detail"]
    assert admin_configured(settings) is False


def test_setup_rejects_a_mismatched_confirmation(client, settings):
    response = _setup_post(client, confirmation=secrets.token_urlsafe(18))

    assert response.status_code == 400
    assert "não conferem" in response.json()["detail"]
    assert admin_configured(settings) is False
