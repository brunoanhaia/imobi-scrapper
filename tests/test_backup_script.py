"""Regression guards for the shell backup/restore safety rules."""

from __future__ import annotations

from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "backup.sh"


def test_dump_and_restore_are_role_agnostic():
    """Dumps must not depend on role ownership or privileges."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "pg_dump --format=custom --no-owner --no-privileges" in text
    assert "pg_restore --clean --if-exists --no-owner --no-privileges" in text


def test_restore_does_not_prune_before_pg_restore():
    """The file being restored must survive the safety dump."""
    text = SCRIPT.read_text(encoding="utf-8")
    restore = text.split("restore)", 1)[1].split(";;", 1)[0]
    assert "do_backup --no-prune" in restore
    assert restore.index("do_backup --no-prune") < restore.index("pg_restore")
    assert "\n        prune" in restore[restore.index("pg_restore") :]


def test_dump_and_restore_prefer_the_application_role():
    """With --no-owner the restoring role owns the tables, so use the app role when set."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'PGUSER="$APP_DB_USER"' in text
    assert 'PGPASSWORD="$APP_DB_PASSWORD"' in text
    assert text.index('PGUSER="$APP_DB_USER"') < text.index("do_backup()")
