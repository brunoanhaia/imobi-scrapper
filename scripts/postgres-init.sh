#!/bin/sh
# Runs once, on an empty Postgres data volume, through /docker-entrypoint-initdb.d.
# Set APP_DB_USER and APP_DB_PASSWORD to create a non-superuser owner for the application.
# Existing volumes do not run this script; see docs/deploy-dockhand.md for the migration.
set -eu

if [ -z "${APP_DB_USER:-}" ] || [ -z "${APP_DB_PASSWORD:-}" ]; then
    echo "postgres-init: APP_DB_USER/APP_DB_PASSWORD not set; keeping the bootstrap superuser"
    return 0 2>/dev/null || exit 0
fi

if [ "$APP_DB_USER" = "${POSTGRES_USER:-postgres}" ]; then
    echo "postgres-init: APP_DB_USER matches POSTGRES_USER; nothing to create"
    return 0 2>/dev/null || exit 0
fi

psql -v ON_ERROR_STOP=1 \
    --username "${POSTGRES_USER:-postgres}" \
    --dbname "${POSTGRES_DB:-postgres}" \
    -v app_user="$APP_DB_USER" \
    -v app_password="$APP_DB_PASSWORD" \
    -v db_name="${POSTGRES_DB:-postgres}" <<'SQL'
SELECT format(
    'CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE',
    :'app_user', :'app_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user')
\gexec

GRANT pg_signal_backend TO :"app_user";
ALTER DATABASE :"db_name" OWNER TO :"app_user";
ALTER SCHEMA public OWNER TO :"app_user";
SQL

echo "postgres-init: application role $APP_DB_USER is ready"
