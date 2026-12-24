"""Database engine, session factory and schema bootstrap."""
# Engines are cached per database URL so tests (each with its own temporary database) and the
# application (a single URL) can coexist in the same process.

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import PROJECT_ROOT, Settings
from .models import Base

logger = logging.getLogger(__name__)


class SchemaError(RuntimeError):
    """The existing database schema is older than this version and cannot be stamped blindly."""

_engines: dict[str, Engine] = {}
_factories: dict[str, sessionmaker[Session]] = {}
_engine_lock = threading.Lock()
# Serializes Alembic/bootstrap across app, scraper and one-shot migrate containers.
_SCHEMA_LOCK_KEY = 0x1A0B1E55


def _ensure_sqlite_dir(url: str) -> None:
    try:
        parsed = make_url(url)
    except ArgumentError:
        return
    if not parsed.drivername.startswith("sqlite") or not parsed.database:
        return
    if parsed.database != ":memory:":
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)


def _sqlite_pragmas(dbapi_connection, _record) -> None:
    """Enable the integrity features SQLite does not turn on by default."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()


def _database_url_with_password(settings: Settings) -> str:
    """Inject the generated app password for CLI commands run through ``compose exec``."""
    url = settings.database_url
    if url.startswith("sqlite:"):
        return url
    password_file = os.environ.get("DATABASE_PASSWORD_FILE") or os.environ.get(
        "APP_DB_PASSWORD_FILE"
    )
    if not password_file:
        return url
    try:
        password = Path(password_file).read_text(encoding="utf-8").strip()
    except OSError:
        return url
    if not password:
        return url
    try:
        parsed = make_url(url)
    except ArgumentError:
        return url
    if parsed.password or not parsed.username:
        return url
    return parsed.set(password=password).render_as_string(hide_password=False)


def init_engine(settings: Settings) -> Engine:
    url = _database_url_with_password(settings)
    with _engine_lock:
        if url in _engines:
            return _engines[url]

        _ensure_sqlite_dir(url)
        is_sqlite = url.startswith("sqlite")
        pool_options = (
            {}
            if is_sqlite
            else {"pool_size": settings.db_pool_size, "max_overflow": settings.db_max_overflow}
        )
        engine = create_engine(
            url,
            pool_pre_ping=not is_sqlite,
            future=True,
            connect_args={"check_same_thread": False} if is_sqlite else {},
            **pool_options,
        )
        if is_sqlite:
            event.listen(engine, "connect", _sqlite_pragmas)
        _engines[url] = engine
        _factories[url] = sessionmaker(bind=engine, expire_on_commit=False, future=True)
        return engine


def get_session_factory(settings: Settings) -> sessionmaker[Session]:
    init_engine(settings)
    with _engine_lock:
        return _factories[_database_url_with_password(settings)]


def create_all(settings: Settings) -> None:
    engine = init_engine(settings)
    Base.metadata.create_all(bind=engine)


def find_migrations_dir() -> Path | None:
    """Locate the Alembic migrations, in the repo or inside the container image."""
    candidates = [
        os.environ.get("IMOVEL_MIGRATIONS_DIR"),
        PROJECT_ROOT / "migrations",
        Path.cwd() / "migrations",
    ]
    for candidate in candidates:
        if candidate and (Path(candidate) / "env.py").exists():
            return Path(candidate)
    return None


def _alembic_config(settings: Settings):
    from alembic.config import Config

    migrations_dir = find_migrations_dir()
    if migrations_dir is None:
        return None
    ini_path = migrations_dir.parent / "alembic.ini"
    config = Config(str(ini_path)) if ini_path.exists() else Config()
    config.set_main_option("script_location", str(migrations_dir))
    url = _database_url_with_password(settings)
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def _missing_columns(engine: Engine) -> list[str]:
    """Columns present in the models but missing from tables that already exist."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    missing: list[str] = []
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        columns = {column["name"] for column in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name not in columns:
                missing.append(f"{table.name}.{column.name}")
    return missing


def _assert_current_schema(engine: Engine) -> None:
    missing = _missing_columns(engine)
    if not missing:
        return
    sample = ", ".join(missing[:10]) + ("..." if len(missing) > 10 else "")
    raise SchemaError(
        "banco sem alembic_version e com schema antigo; faltam colunas: "
        f"{sample}. Restaure um dump versionado ou faça o upgrade manual."
    )


def ensure_schema(settings: Settings) -> None:
    """Bring the database to the current schema (run migrations or bootstrap a fresh one)."""
    # Versioned database: run pending Alembic revisions. Fresh or legacy database (no
    # ``alembic_version``): create the current schema and stamp it, but only when the existing
    # tables already have every current column.
    engine = init_engine(settings)
    config = _alembic_config(settings)
    if config is None:
        logger.warning("alembic migrations not found; falling back to create_all")
        _assert_current_schema(engine)
        Base.metadata.create_all(bind=engine)
        return

    from alembic import command

    lock_connection = None
    if engine.dialect.name == "postgresql":
        lock_connection = create_engine(engine.url, poolclass=NullPool).connect()
        lock_connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": _SCHEMA_LOCK_KEY})
        lock_connection.commit()

    try:
        if inspect(engine).has_table("alembic_version"):
            command.upgrade(config, "head")
            return

        _assert_current_schema(engine)
        Base.metadata.create_all(bind=engine)
        command.stamp(config, "head")
    finally:
        if lock_connection is not None:
            lock_connection.execute(
                text("SELECT pg_advisory_unlock(:key)"), {"key": _SCHEMA_LOCK_KEY}
            )
            lock_connection.commit()
            lock_connection.close()


@contextmanager
def streaming_session(settings: Settings) -> Iterator[Session]:
    """A dedicated connection for long downloads, outside the shared application pool."""
    url = _database_url_with_password(settings)
    is_sqlite = url.startswith("sqlite")
    engine = create_engine(
        url,
        poolclass=NullPool,
        future=True,
        connect_args={"check_same_thread": False} if is_sqlite else {},
    )
    if is_sqlite:
        event.listen(engine, "connect", _sqlite_pragmas)
    session = sessionmaker(bind=engine, expire_on_commit=False, future=True)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()


@contextmanager
def session_scope(settings: Settings) -> Iterator[Session]:
    session = get_session_factory(settings)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
