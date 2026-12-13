"""The Postgres entrypoint generates the secret files and rotates the roles."""

from __future__ import annotations

import os
import subprocess  # nosec - fixed scripts, no user input
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "db-entrypoint.sh"
ROTATE_SQL = Path(__file__).resolve().parents[1] / "scripts" / "db-rotate.sql"


def _fake(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def test_db_entrypoint_generates_secrets_and_applies_the_rotation(tmp_path):
    secrets = tmp_path / "secrets"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    psql_log = tmp_path / "psql.sql"
    psql_args = tmp_path / "psql.args"

    _fake(bin_dir / "pg_isready", "exit 0")
    _fake(
        bin_dir / "psql",
        'printf "%s\\n" "$@" > "$PSQL_ARGS"\n'
        'for arg in "$@"; do last="$arg"; done\ncp "$last" "$PSQL_LOG"',
    )
    # Keep the fake server alive long enough for the two readiness probes.
    _fake(bin_dir / "docker-entrypoint.sh", "sleep 3")

    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "SECRETS_DIR": str(secrets),
        "DOCKER_ENTRYPOINT": str(bin_dir / "docker-entrypoint.sh"),
        "DB_ROTATE_SQL": str(ROTATE_SQL),
        "PSQL_LOG": str(psql_log),
        "PSQL_ARGS": str(psql_args),
        "POSTGRES_USER": "imovel",
        "POSTGRES_DB": "imovel",
        "APP_DB_USER": "imovel_app",
        "APP_UID": str(os.getuid()),
        "APP_GID": str(os.getgid()),
    }

    subprocess.run(  # nosec - fixed script, no user input
        ["sh", str(SCRIPT)], env=env, check=True, timeout=30
    )

    postgres_password = (secrets / "postgres_password").read_text(encoding="utf-8").strip()
    app_password = (secrets / "app_db_password").read_text(encoding="utf-8").strip()
    assert len(postgres_password) == 64
    assert len(app_password) == 64
    assert (secrets / "db_ready").exists()
    assert (secrets / "app_db_password").stat().st_mode & 0o777 == 0o600
    assert (secrets / "app_db_password").stat().st_uid == os.getuid()

    applied = psql_log.read_text(encoding="utf-8")
    assert "ALTER ROLE" in applied
    assert postgres_password in applied
    assert app_password in applied

    args = psql_args.read_text(encoding="utf-8")
    assert "app_user=imovel_app" in args
    assert "bootstrap_user=imovel" in args
    assert "db_name=imovel" in args
