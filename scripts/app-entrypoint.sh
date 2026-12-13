#!/bin/sh
# Container entrypoint: use the least-privilege database role when APP_DB_* is configured.
# Existing deployments that do not set APP_DB_USER/APP_DB_PASSWORD keep the DATABASE_URL
# supplied by Compose (the bootstrap superuser), so the upgrade is backward compatible.
set -eu

if [ -n "${APP_DB_USER:-}" ] && [ -n "${APP_DB_PASSWORD:-}" ]; then
    # The password is interpolated into a URL; use a URL-safe value (the quickstart generates
    # hex secrets) or percent-encode it in APP_DB_PASSWORD.
    DATABASE_URL="postgresql+psycopg://${APP_DB_USER}:${APP_DB_PASSWORD}@${DB_HOST:-db}:${DB_PORT:-5432}/${POSTGRES_DB:-imovel}"
    export DATABASE_URL
fi

exec "$@"
