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


def test_dump_is_written_atomically():
    """An interrupted pg_dump must not leave a truncated archive in the prune set."""
    text = SCRIPT.read_text(encoding="utf-8")
    do_backup = text.split("do_backup()", 1)[1].split("\n}", 1)[0]
    assert 'tmp="${target}.tmp.$$"' in do_backup
    assert '--file "$tmp"' in do_backup
    assert 'mv "$tmp" "$target"' in do_backup
    assert '--file "$target"' not in do_backup


def test_restore_resets_and_loads_in_one_transaction():
    """Old dumps do not DROP tables created by newer migrations."""
    text = SCRIPT.read_text(encoding="utf-8")
    restore = text.split("restore)", 1)[1].split(";;", 1)[0]
    assert "DROP SCHEMA IF EXISTS public CASCADE" in restore
    assert "pg_terminate_backend" in restore
    assert restore.index("pg_restore") < restore.index("--single-transaction")
    assert restore.index("--single-transaction") < restore.index("DROP SCHEMA") < restore.rindex('-f "$sql"')


def test_loop_stops_on_sigterm():
    """Check that the loop traps SIGTERM and exits cleanly."""
    text = SCRIPT.read_text(encoding="utf-8")
    loop = text.split("loop)", 1)[1].split(";;", 1)[0]
    assert "trap 'exit 0' TERM INT" in loop


def test_backup_checks_the_atomic_rename():
    """A failed mv must remove the temp archive and report failure before pruning."""
    text = SCRIPT.read_text(encoding="utf-8")
    do_backup = text.split("do_backup()", 1)[1].split("\n}", 1)[0]
    assert 'if ! mv "$tmp" "$target"' in do_backup
    assert 'rm -f "$tmp"' in do_backup
    assert "return 1" in do_backup
