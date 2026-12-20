---
name: imovel-schema-backup
description: Use when changing SQLAlchemy models, Alembic migrations, seed data, backup/restore behavior, or database schema in imobi-scrapper. Covers safe migrations, cross-version .dump compatibility, and regression tests.
---

# Schema, migrations, and backups

Read `AGENTS.md` sections 2–3 and `docs/backup-restore.md` before editing.

## Workflow

1. Inspect the current Alembic head and existing revisions under `migrations/versions/`.
   Never edit or renumber historical revisions; add a new revision whose `down_revision` is the
   current head.
2. For model changes in `src/imovel/models.py`:
   - create the migration with `alembic revision` (autogenerate when appropriate, then review
     every operation and server/default value manually);
   - make `upgrade()` create the schema **and** any required singleton/default rows so an
     existing database and a restored older `.dump` both end in a valid state;
   - make `downgrade()` cleanly reverse the new revision;
   - keep runtime fallbacks secure for databases that have not yet been migrated.
3. Preserve backup compatibility:
   - keep `--no-owner --no-privileges` on `pg_dump`/`pg_restore` in `src/imovel/backup.py`;
   - keep `pg_restore --dbname <current_db>` without `--create` in `src/imovel/backup.py` and
     `scripts/backup.sh`;
   - keep `SAFETY_PREFIX = "pre-restore-"` unchanged unless stored safety-dump filenames are
     migrated in the same change;
   - never prune backups before `pg_restore` has finished;
   - keep `seed()` idempotent so existing `triage` and `criteria` rows are preserved.
4. Add regression coverage:
   - `tests/test_schema.py` for fresh migration + seed/table checks;
   - `tests/test_web.py` for model/API/backup/restore behavior and auth defaults;
   - `tests/test_backup.py` / `tests/test_backup_script.py` when backup or restore changes.
5. Run `ruff check .` and `pytest -q`. When possible, verify migration round-trip
   (`alembic upgrade head`, `downgrade`, `upgrade head`) and the Postgres migration job.

## Guardrails

- Do not rewrite history or drop data in a migration without an explicit compatibility plan.
- Keep dynamic SQL identifiers parameterized with `psycopg.sql.Identifier` / `sql.Literal`.
- Never commit real dumps, credentials, or production database URLs.
