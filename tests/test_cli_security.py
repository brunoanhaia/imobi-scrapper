"""The CLI refuses to expose development credentials on a public bind address."""

from __future__ import annotations

from typer.testing import CliRunner

from imovel.cli import _is_loopback, app


def test_loopback_detection():
    assert _is_loopback("127.0.0.1")
    assert _is_loopback("localhost")
    assert _is_loopback("::1")
    assert not _is_loopback("0.0.0.0")
    assert not _is_loopback("192.168.1.10")


def test_serve_refuses_public_bind_with_default_credentials(monkeypatch):
    for name in ("ADMIN_PASSWORD", "ADMIN_SECRET_KEY", "ALLOWED_HOSTS", "ALLOW_INSECURE_DEFAULTS"):
        monkeypatch.delenv(name, raising=False)

    result = CliRunner().invoke(app, ["serve", "--host", "0.0.0.0", "--port", "0"])

    assert result.exit_code == 2
    assert "development credentials" in result.output


def test_serve_refuses_empty_secrets_even_on_loopback(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("ADMIN_SECRET_KEY", "")
    monkeypatch.delenv("ALLOW_INSECURE_DEFAULTS", raising=False)

    result = CliRunner().invoke(app, ["serve", "--host", "127.0.0.1", "--port", "0"])

    assert result.exit_code == 2
