"""The container entrypoint switches to the optional least-privilege database role."""

from __future__ import annotations

import os
import subprocess  # nosec B404 - the entrypoint is a shell script under test
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "app-entrypoint.sh"


def _entrypoint_env(extra: dict[str, str]) -> dict[str, str]:
    env = {"PATH": os.environ["PATH"]}
    env.update(extra)
    return env


def _run_entrypoint(extra: dict[str, str]) -> str:
    result = subprocess.run(  # nosec B603 - fixed script, no user input
        ["sh", str(SCRIPT), "sh", "-c", 'printf %s "${DATABASE_URL:-}"'],  # nosec B607
        env=_entrypoint_env(extra),
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_entrypoint_switches_to_the_app_role():
    url = _run_entrypoint(
        {
            "APP_DB_USER": "imovel_app",
            "APP_DB_PASSWORD": "synthetic-password",  # nosec B105 - test fixture
            "POSTGRES_DB": "imovel",
            "DATABASE_URL": "postgresql+psycopg://superuser:secret@db:5432/imovel",
        }
    )
    assert url == "postgresql+psycopg://imovel_app:synthetic-password@db:5432/imovel"


def test_entrypoint_preserves_a_custom_database_from_the_url():
    url = _run_entrypoint(
        {
            "APP_DB_USER": "imovel_app",
            "APP_DB_PASSWORD": "synthetic-password",  # nosec B105 - test fixture
            "DATABASE_URL": "postgresql+psycopg://superuser:secret@db:5432/custom",
        }
    )
    assert url == "postgresql+psycopg://imovel_app:synthetic-password@db:5432/custom"


def test_entrypoint_url_encodes_only_the_connection_password():
    url = _run_entrypoint(
        {
            "APP_DB_USER": "imovel_app",
            "APP_DB_PASSWORD": "p%40ss/word",  # nosec B105 - test fixture
            "POSTGRES_DB": "imovel",
            "DATABASE_URL": "postgresql+psycopg://superuser:secret@db:5432/imovel",
        }
    )
    assert url == "postgresql+psycopg://imovel_app:p%2540ss%2Fword@db:5432/imovel"


def test_entrypoint_keeps_the_compose_url_without_an_app_role():
    url = _run_entrypoint({"DATABASE_URL": "sentinel"})
    assert url == "sentinel"


def test_entrypoint_ignores_an_incomplete_app_role():
    url = _run_entrypoint(
        {
            "APP_DB_USER": "imovel_app",
            "APP_DB_PASSWORD": "",  # nosec B105 - incomplete role is the case under test
            "DATABASE_URL": "sentinel",
        }
    )
    assert url == "sentinel"
