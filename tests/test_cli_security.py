"""The CLI refuses to expose development credentials on a public bind address."""

from __future__ import annotations

from typer.testing import CliRunner

from imovel.cli import _is_loopback, app


def test_loopback_detection():
    assert _is_loopback("127.0.0.1")
    assert _is_loopback("localhost")
    assert _is_loopback("::1")
    assert not _is_loopback("0.0.0.0")  # nosec B104 - address under test
    assert not _is_loopback("192.168.1.10")


def test_serve_refuses_public_bind_with_default_credentials(monkeypatch, tmp_path):
    # A developer .env would supply strong secrets and let ``serve`` start a real server.
    monkeypatch.chdir(tmp_path)
    for name in ("ALLOWED_HOSTS", "ALLOW_INSECURE_DEFAULTS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    monkeypatch.setenv("ADMIN_SECRET_KEY", "insecure-development-key")

    result = CliRunner().invoke(
        app,
        ["serve", "--host", "0.0.0.0", "--port", "0"],  # nosec B104 - bind under test
    )

    assert result.exit_code == 2
    assert "development credentials" in result.output


def test_serve_refuses_empty_secrets_even_on_loopback(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("ADMIN_SECRET_KEY", "")
    monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("ALLOW_INSECURE_DEFAULTS", raising=False)

    result = CliRunner().invoke(app, ["serve", "--host", "127.0.0.1", "--port", "0"])

    assert result.exit_code == 2
