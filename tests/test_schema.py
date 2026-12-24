"""Schema bootstrap: Alembic for existing databases, create_all + stamp for new ones."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from imovel.config import Settings
from imovel.db import (
    SchemaError,
    create_all,
    ensure_schema,
    find_migrations_dir,
    init_engine,
    session_scope,
)
from imovel.models import AppSetting, Criteria, Source
from imovel.seed import seed


def _settings(tmp_path) -> Settings:
    return Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'schema.db'}")


def test_migrations_dir_is_available():
    assert find_migrations_dir() is not None


def test_ensure_schema_creates_and_stamps(tmp_path):
    settings = _settings(tmp_path)

    ensure_schema(settings)

    engine = init_engine(settings)
    inspector = inspect(engine)
    assert inspector.has_table("listing")
    assert inspector.has_table("triage")
    assert inspector.has_table("alembic_version")

    columns = {column["name"] for column in inspector.get_columns("listing")}
    assert {"group_key", "area_land", "area_usable", "price", "deactivated_reason"} <= columns

    triage_columns = {column["name"] for column in inspector.get_columns("triage")}
    assert "classified_at" in triage_columns

    assert "ix_run_started_at" in {i["name"] for i in inspector.get_indexes("run")}
    assert inspector.has_table("app_setting")
    assert "ix_price_history_seen_at" in {
        i["name"] for i in inspector.get_indexes("price_history")
    }
    indexes = {index["name"] for index in inspector.get_indexes("listing")}
    assert {
        "ix_listing_active_first_seen",
        "ix_listing_active_neighborhood",
        "ix_listing_active_price",
    } <= indexes
    assert "ix_listing_active" not in indexes
    assert "ix_listing_source_id" not in indexes


def test_ensure_schema_is_idempotent(tmp_path):
    settings = _settings(tmp_path)
    ensure_schema(settings)
    ensure_schema(settings)  # must not raise nor duplicate anything

    engine = init_engine(settings)
    assert inspect(engine).has_table("listing")


def test_complete_but_unstamped_schema_is_stamped(tmp_path):
    settings = _settings(tmp_path)
    create_all(settings)  # tables, but no alembic_version

    ensure_schema(settings)

    assert inspect(init_engine(settings)).has_table("alembic_version")


def test_legacy_schema_with_missing_columns_is_rejected(tmp_path):
    settings = _settings(tmp_path)
    engine = init_engine(settings)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE listing (id INTEGER PRIMARY KEY, source_id VARCHAR(64))"
        )

    with pytest.raises(SchemaError, match="schema antigo"):
        ensure_schema(settings)


def test_alembic_first_seed_works_on_an_empty_database(tmp_path):
    """The deploy migrate container runs Alembic before seed inserts the criteria row."""
    settings = _settings(tmp_path)
    repo = Path(__file__).resolve().parents[1]
    config = Config(str(repo / "alembic.ini"))
    config.set_main_option("script_location", str(repo / "migrations"))
    config.set_main_option("sqlalchemy.url", settings.database_url)

    command.upgrade(config, "head")
    with session_scope(settings) as session:
        row = session.get(AppSetting, 1)
        assert row is not None
        assert row.require_login is True
    stats = seed(settings)

    assert stats["criteria_created"] == 1
    assert inspect(init_engine(settings)).has_table("notification_settings")


def test_criteria_prices_stay_inside_the_column_domain():
    """Admin and CLI writers cannot overflow the NUMERIC(12, 2) criteria columns."""
    row = Criteria(min_price=Decimal("-10"), max_price=Decimal("1000000000000000000000"))
    assert row.min_price == Decimal("0")
    assert row.max_price == Decimal("9999999999.99")


def test_alembic_keeps_existing_loggers_alive():
    """fileConfig's default disables uvicorn loggers after every migration."""
    text = (Path(__file__).resolve().parents[1] / "migrations" / "env.py").read_text(encoding="utf-8")
    assert "disable_existing_loggers=False" in text


def test_source_id_length_is_rejected():
    """The admin cannot create a source id that overflows VARCHAR(64)."""
    with pytest.raises(ValueError, match="64"):
        Source(id="x" * 65, name="Too long", type="json_ld")


def test_alembic_does_not_disable_the_application_loggers(tmp_path):
    """fileConfig must not silence loggers that already exist in the process."""
    import logging

    logger = logging.getLogger("imovel.pipeline")
    logger.disabled = False

    ensure_schema(_settings(tmp_path))

    assert logger.disabled is False


def test_offline_migrations_use_the_injected_url(tmp_path, monkeypatch, capsys):
    """The alembic CLI must not load/validate the app settings when the URL is provided."""
    repo = Path(__file__).resolve().parents[1]
    config = Config(str(repo / "alembic.ini"))
    config.set_main_option("script_location", str(repo / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{tmp_path / 'offline.db'}")

    def fail() -> None:
        raise AssertionError("get_settings must not run when sqlalchemy.url is set")

    monkeypatch.setattr("imovel.config.get_settings", fail)

    command.upgrade(config, "head", sql=True)
    sql = capsys.readouterr().out

    assert "CREATE TABLE listing" in sql or "create table listing" in sql.lower()


def test_seed_uses_the_configured_criteria_defaults(tmp_path):
    """New installs must honour CRITERIA_MIN_PRICE/MAX_PRICE and the page/item budgets."""
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'seed.db'}",
        criteria_min_price=250_000,
        criteria_max_price=750_000,
        max_pages_per_source=7,
        max_items_per_run=42,
    )

    seed(settings)

    with session_scope(settings) as session:
        criteria = session.get(Criteria, 1)
        assert criteria.min_price == Decimal("250000")
        assert criteria.max_price == Decimal("750000")
        assert criteria.max_pages_per_source == 7
        assert criteria.max_items_per_run == 42


def test_sqlite_enables_foreign_keys_and_accepts_driver_urls(tmp_path):
    """CASCADE deletes need the pragma, and sqlite+pysqlite URLs must create the parent dir."""
    nested = tmp_path / "a" / "b" / "db.sqlite"
    settings = Settings(_env_file=None, database_url=f"sqlite+pysqlite:///{nested}")

    engine = init_engine(settings)

    assert nested.parent.is_dir()
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000


def test_streaming_session_applies_sqlite_pragmas_and_engine_cache_is_locked(tmp_path):
    """Streaming connections enforce FK cascades; concurrent init_engine shares one engine."""
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import text

    from imovel.db import streaming_session
    from imovel.models import Listing, Triage

    settings = _settings(tmp_path)
    create_all(settings)
    with session_scope(settings) as session:
        session.add(Source(id="s", name="S", type="json_ld", config={}))
        listing = Listing(source_id="s", external_id="1", url="https://example.com/1")
        session.add(listing)
        session.flush()
        listing_id = listing.id
        session.add(Triage(listing_id=listing_id))

    with streaming_session(settings) as stream:
        assert stream.execute(text("PRAGMA foreign_keys")).scalar() == 1
        stream.execute(text("DELETE FROM listing WHERE id = :id"), {"id": listing_id})
        stream.flush()

    with session_scope(settings) as session:
        assert session.get(Triage, listing_id) is None

    import threading

    race = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'race.db'}")
    barrier = threading.Barrier(4)

    def start(_i: int):
        barrier.wait()
        return init_engine(race)

    with ThreadPoolExecutor(max_workers=4) as pool:
        engines = list(pool.map(start, range(4)))
    assert len({id(engine) for engine in engines}) == 1
