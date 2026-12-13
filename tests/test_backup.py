"""Backup locking and SQLite restore sidecars."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from imovel.backup import BackupBusy, BackupManager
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
