"""CLI smoke tests for the version commands."""

from __future__ import annotations

from decimal import Decimal

from typer.testing import CliRunner

from imovel import __version__
from imovel.cli import app
from imovel.config import Settings
from imovel.db import ensure_schema, session_scope
from imovel.http import HttpError
from imovel.models import Criteria


def test_version_command():
    """The version command prints the packaged version."""
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_version_option():
    """The eager --version option works without a command."""
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_probe_rejects_non_http_urls():
    """A diagnostic command must not try to read local files or other schemes."""
    result = CliRunner().invoke(app, ["probe", "file:///etc/passwd"])
    assert result.exit_code == 2
    assert "http" in result.output.lower()


def test_probe_reports_fetch_errors(monkeypatch):
    """Network failures get a short message instead of a traceback."""
    def boom(*_args, **_kwargs):
        raise HttpError("boom")

    monkeypatch.setattr("imovel.cli.run_probe", boom)
    result = CliRunner().invoke(app, ["probe", "https://example.com"])
    assert result.exit_code == 1
    assert "boom" in result.output


def test_scrape_rejects_out_of_range_price_overrides():
    """The CLI must not persist a value outside NUMERIC(12, 2) in the criteria row."""
    result = CliRunner().invoke(app, ["scrape", "--max-price", "1000000000000"])
    assert result.exit_code == 2
    assert "between 0 and" in result.output


def test_check_links_rejects_an_unknown_source(tmp_path, monkeypatch):
    """A typo in --source must fail instead of silently checking nothing."""
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path / 'cli.db'}"
    )
    ensure_schema(settings)
    monkeypatch.setattr("imovel.cli.get_settings", lambda: settings)

    result = CliRunner().invoke(app, ["check-links", "--source", "nope"])

    assert result.exit_code == 2
    assert "unknown source" in result.output


def test_scrape_rejects_an_inverted_price_window():
    result = CliRunner().invoke(app, ["scrape", "--min-price", "500", "--max-price", "100"])
    assert result.exit_code == 2
    assert "min-price" in result.output


def test_scrape_rejects_an_effective_inverted_price_window(tmp_path, monkeypatch):
    """A CLI override outside the saved criteria window exits cleanly with code 2."""
    settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'cli.db'}")
    ensure_schema(settings)
    with session_scope(settings) as db:
        db.add(
            Criteria(
                id=1,
                min_price=Decimal("100000"),
                max_price=Decimal("600000"),
                property_types=["house"],
                neighborhoods=[],
                max_pages_per_source=5,
                max_items_per_run=10,
            )
        )
    monkeypatch.setattr("imovel.cli.get_settings", lambda: settings)

    result = CliRunner().invoke(app, ["scrape", "--max-price", "50000"])

    assert result.exit_code == 2
    assert "min_price" in result.output


def test_check_links_rejects_a_non_positive_limit(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'cli.db'}")
    ensure_schema(settings)
    monkeypatch.setattr("imovel.cli.get_settings", lambda: settings)

    result = CliRunner().invoke(app, ["check-links", "--limit", "0"])

    assert result.exit_code == 2
    assert "positive" in result.output


def test_prune_rejects_negative_retention(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'cli.db'}")
    ensure_schema(settings)
    monkeypatch.setattr("imovel.cli.get_settings", lambda: settings)

    result = CliRunner().invoke(app, ["prune", "--runs", "-1"])

    assert result.exit_code == 2
    assert "non-negative" in result.output
