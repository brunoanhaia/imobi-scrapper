"""The container entrypoint switches to the optional least-privilege database role."""

from __future__ import annotations

import os
import subprocess  # nosec B404 - the entrypoint is a shell script under test
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "app-entrypoint.sh"


def _entrypoint_env(extra: dict[str, str]) -> dict[str, str]:
    env = {"PATH": os.pathsep.join((str(Path(sys.executable).parent), os.environ["PATH"]))}
    env.update(extra)
    return env


def _run_entrypoint(extra: dict[str, str]) -> str:
    result = subprocess.run(  # nosec B603, B607 - fixed script, no user input
        ["sh", str(SCRIPT), "sh", "-c", 'printf %s "${DATABASE_URL:-}"'],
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


def test_entrypoint_reads_the_app_password_file(tmp_path):
    secret = tmp_path / "app_db_password"
    secret.write_text("synthetic-password\n", encoding="utf-8")
    url = _run_entrypoint(
        {
            "APP_DB_USER": "imovel_app",
            "APP_DB_PASSWORD_FILE": str(secret),
            "POSTGRES_DB": "imovel",
            "DATABASE_URL": "postgresql+psycopg://superuser:secret@db:5432/imovel",
        }
    )
    assert url == "postgresql+psycopg://imovel_app:synthetic-password@db:5432/imovel"


def test_entrypoint_file_overrides_a_stale_env_password(tmp_path):
    secret = tmp_path / "app_db_password"
    secret.write_text("fresh-password\n", encoding="utf-8")
    url = _run_entrypoint(
        {
            "APP_DB_USER": "imovel_app",
            "APP_DB_PASSWORD": "stale-password",  # nosec B105 - test fixture
            "APP_DB_PASSWORD_FILE": str(secret),
            "POSTGRES_DB": "imovel",
            "DATABASE_URL": "postgresql+psycopg://superuser:secret@db:5432/imovel",
        }
    )
    assert url == "postgresql+psycopg://imovel_app:fresh-password@db:5432/imovel"


def test_entrypoint_reads_the_bootstrap_password_file(tmp_path):
    secret = tmp_path / "database_password"
    secret.write_text("bootstrap-secret\n", encoding="utf-8")
    url = _run_entrypoint(
        {
            "DATABASE_URL": "postgresql+psycopg://imovel@db:5432/imovel",
            "DATABASE_PASSWORD_FILE": str(secret),
        }
    )
    assert url == "postgresql+psycopg://imovel:bootstrap-secret@db:5432/imovel"


def test_entrypoint_injects_and_encodes_the_bootstrap_password():
    """Compose passes the password separately so '@', '/', ':' and '%' are always safe."""
    url = _run_entrypoint(
        {
            "DATABASE_URL": "postgresql+psycopg://imovel@db:5432/imovel?sslmode=require",
            "DATABASE_PASSWORD": "p@ss/word%",  # nosec B105 - test fixture
        }
    )
    assert url == (
        "postgresql+psycopg://imovel:p%40ss%2Fword%25@db:5432/imovel?sslmode=require"
    )


def test_entrypoint_uses_sqlalchemy_url_syntax():
    password = "p@ss/word% +"
    url = _run_entrypoint(
        {
            "DATABASE_URL": (
                "postgresql+psycopg://user#name@[::1]:5432/my%20db"
                "?host=first&host=second&sslmode=verify-full&application_name="
            ),
            "DATABASE_PASSWORD": password,
        }
    )
    parsed = make_url(url, keep_blank_values=True)
    assert (parsed.username, parsed.password) == ("user#name", password)
    assert (parsed.host, parsed.port, parsed.database) == ("::1", 5432, "my db")
    assert parsed.query == {
        "host": ("first", "second"), "sslmode": "verify-full", "application_name": ""
    }


def test_entrypoint_leaves_a_url_without_a_user_untouched():
    original = "postgresql+psycopg://db:5432/imovel?sslmode=require&application_name="
    url = _run_entrypoint(
        {
            "DATABASE_URL": original,
            "DATABASE_PASSWORD": "synthetic-password",  # nosec B105 - test fixture
        }
    )
    assert url == original


def test_entrypoint_prefers_the_app_role_over_the_bootstrap_password():
    url = _run_entrypoint(
        {
            "APP_DB_USER": "imovel_app",
            "APP_DB_PASSWORD": "app-secret",  # nosec B105 - test fixture
            "DATABASE_PASSWORD": "bootstrap-secret",  # nosec B105 - test fixture
            "DATABASE_URL": "postgresql+psycopg://imovel@db:5432/imovel",
        }
    )
    assert url == "postgresql+psycopg://imovel_app:app-secret@db:5432/imovel"
