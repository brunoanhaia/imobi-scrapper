"""Alembic environment: the URL and metadata come from the application itself."""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from imovel.models import Base  # noqa: E402

config = context.config
SQLALCHEMY_URL = "sqlalchemy.url"

if config.config_file_name is not None:
    # Keep the application loggers (uvicorn access logs included) alive: the default
    # ``disable_existing_loggers=True`` silences the server after every migration.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# alembic uses %-interpolation on option values; passwords may contain %.
# When the app drives the migration it already passed the URL, so only load the application
# settings (which validate the deployment environment) when running the alembic CLI alone.
if not config.get_main_option(SQLALCHEMY_URL):
    from imovel.config import get_settings  # noqa: PLC0415

    config.set_main_option(
        SQLALCHEMY_URL, get_settings().database_url.replace("%", "%%")
    )

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option(SQLALCHEMY_URL),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
