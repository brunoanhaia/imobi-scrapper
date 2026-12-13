"""Settings that are safe to keep in the environment file."""

from __future__ import annotations

import secrets

from sqlalchemy.engine import make_url

from imovel.config import Settings
from imovel.db import _database_url_with_password


def test_session_cookie_uses_the_host_prefix_only_on_https():
    plain = Settings(_env_file=None)
    secure = Settings(_env_file=None, session_https_only=True)
    assert plain.session_cookie == "session"
    assert secure.session_cookie == "__Host-session"


def test_admin_secrets_are_optional_and_generated_elsewhere():
    settings = Settings(_env_file=None)
    assert not settings.admin_secret_key
    assert not settings.setup_token


def test_allowed_hosts_accepts_the_container_healthcheck_names():
    settings = Settings(_env_file=None, allowed_hosts="imoveis.example.com")
    assert settings.allowed_host_list == ["imoveis.example.com", "localhost", "127.0.0.1"]


def test_database_url_injects_the_generated_password_file(tmp_path, monkeypatch):
    secret = tmp_path / "app_db_password"
    password = secrets.token_urlsafe(12)
    secret.write_text(f"{password}\n", encoding="utf-8")
    monkeypatch.setenv("APP_DB_PASSWORD_FILE", str(secret))
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://imovel_app@db:5432/imovel",
    )

    parsed = make_url(_database_url_with_password(settings))

    assert parsed.username == "imovel_app"
    assert parsed.password == password


def test_database_url_keeps_an_existing_password(tmp_path, monkeypatch):
    secret = tmp_path / "app_db_password"
    explicit = secrets.token_urlsafe(12)
    secret.write_text(f"{explicit}\n", encoding="utf-8")
    monkeypatch.setenv("APP_DB_PASSWORD_FILE", str(secret))
    settings = Settings(
        _env_file=None,
        database_url=f"postgresql+psycopg://imovel_app:{explicit}@db:5432/imovel",
    )

    assert make_url(_database_url_with_password(settings)).password == explicit
