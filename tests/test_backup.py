"""Backup locking and SQLite restore sidecars."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy.engine import make_url

from imovel.backup import SAFETY_KEEP, BackupBusy, BackupError, BackupManager
from imovel.config import Settings


def _settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
        state_dir=str(tmp_path),
        backup_dir=str(tmp_path / "backups"),
    )


def test_second_manager_cannot_dump_concurrently(tmp_path):
    """A second worker must not dump while the flock is held."""
    settings = _settings(tmp_path)
    first = BackupManager(settings)
    second = BackupManager(settings)

    with first._exclusive():
        with pytest.raises(BackupBusy):
            second.create_download()


def test_sqlite_restore_removes_wal_sidecars(tmp_path):
    """A restore must not leave a stale WAL next to the new database file."""
    settings = _settings(tmp_path)
    manager = BackupManager(settings)
    target = Path(make_url(settings.database_url).database or "")
    source = tmp_path / "source.sqlite"
    with closing(sqlite3.connect(source)) as connection:
        connection.execute("CREATE TABLE t (x INTEGER)")
        connection.commit()

    sidecars = [Path(f"{target}{suffix}") for suffix in ("-wal", "-shm", "-journal")]
    for sidecar in sidecars:
        sidecar.write_text("stale", encoding="utf-8")

    manager._restore_sqlite(source)

    assert target.read_bytes()
    assert not any(sidecar.exists() for sidecar in sidecars)


def test_terminate_connections_preserves_credentials_and_tls_options(tmp_path, monkeypatch):
    """libpq must receive decoded credentials and the TLS options from the URL."""
    settings = Settings(
        _env_file=None,
        database_url=(
            "postgresql+psycopg://app%40role:p%2540ss%20w0rd%27x@db:5432/imovel"
            "?sslmode=verify-full&sslrootcert=%2Fcerts%2Froot.pem&connect_timeout=7"
        ),
        state_dir=str(tmp_path),
        backup_dir=str(tmp_path / "backups"),
    )
    manager = BackupManager(settings)
    captured: dict[str, str] = {}

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def execute(self, statement):
            captured["sql"] = str(statement)

    def connect(conninfo, **_kwargs):
        captured["conninfo"] = conninfo
        return Connection()

    monkeypatch.setattr("imovel.backup.psycopg.connect", connect)
    manager._terminate_connections()

    parsed = conninfo_to_dict(captured["conninfo"])
    assert parsed["user"] == "app@role"
    assert parsed["sslmode"] == "verify-full"
    assert parsed["sslrootcert"] == "/certs/root.pem"
    assert parsed["connect_timeout"] == "7"
    assert parsed["password"] == "p%40ss w0rd'x"
    assert "pg_terminate_backend" in captured["sql"]


def test_failed_restore_keeps_the_safety_dump(tmp_path):
    """A failed _apply must not prune the archive that can still rescue the database."""
    db = tmp_path / "db.sqlite"
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("CREATE TABLE admin (id INTEGER)")
    manager = BackupManager(
        Settings(
            _env_file=None,
            database_url=f"sqlite:///{db}",
            backup_dir=str(tmp_path / "backups"),
            state_dir=str(tmp_path / "state"),
        )
    )

    originals = [manager.directory / f"pre-restore-{i}.dump" for i in range(SAFETY_KEEP + 1)]
    for archive in originals:
        archive.touch()

    def fail(_uploaded):
        raise BackupError("boom")

    manager._apply = fail  # type: ignore[method-assign]
    with pytest.raises(BackupError):
        manager.restore(db)

    assert set(originals) < set(manager.directory.glob("pre-restore-*.dump"))
