"""Administrator account storage and the CLI recovery command."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from imovel.admin_account import (
    admin_configured,
    create_admin,
    update_admin_credentials,
    verify_admin,
    verify_admin_password,
)
from imovel.cli import app
from imovel.config import Settings
from imovel.db import ensure_schema

PASSWORD = "a-long-admin-password"  # nosec B105 - test fixture


def _settings(tmp_path) -> Settings:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'admin.db'}",
        state_dir=str(tmp_path),
    )
    ensure_schema(settings)
    return settings


def test_create_and_verify_admin(tmp_path):
    settings = _settings(tmp_path)

    assert create_admin(settings, "admin", PASSWORD) is True
    assert create_admin(settings, "other", "another-long-password") is False
    assert admin_configured(settings) is True
    assert verify_admin(settings, "admin", PASSWORD) is True
    assert verify_admin(settings, "admin", "wrong-password") is False
    assert verify_admin(settings, "other", PASSWORD) is False
    assert verify_admin_password(settings, PASSWORD) is True


def test_update_admin_credentials_replaces_the_hash(tmp_path):
    settings = _settings(tmp_path)
    create_admin(settings, "admin", PASSWORD)

    update_admin_credentials(settings, "admin", "another-long-password")

    assert verify_admin(settings, "admin", "another-long-password") is True
    assert verify_admin(settings, "admin", PASSWORD) is False


def test_cli_admin_reset_creates_the_account(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    monkeypatch.setattr("imovel.cli.get_settings", lambda: settings)

    result = CliRunner().invoke(
        app,
        ["admin", "reset", "--username", "admin"],
        input=f"{PASSWORD}\n{PASSWORD}\n",
    )

    assert result.exit_code == 0, result.output
    assert verify_admin(settings, "admin", PASSWORD) is True
    assert (Path(settings.state_dir) / "admin_configured").exists()
