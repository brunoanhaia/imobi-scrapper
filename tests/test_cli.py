"""CLI smoke tests for the version commands."""

from __future__ import annotations

from typer.testing import CliRunner

from imovel import __version__
from imovel.cli import app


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
