#!/bin/sh
# Container entrypoint: use the least-privilege database role from the generated secret file.
# APP_DB_PASSWORD_FILE is written by the db entrypoint; the legacy APP_DB_USER/APP_DB_PASSWORD
# pair and DATABASE_PASSWORD/DATABASE_URL fallbacks keep local and older setups working.
set -eu

# The container secrets are generated on first boot; read them without exporting the values
# into the Compose environment (which ``docker inspect`` would expose).
if [ -n "${APP_DB_PASSWORD_FILE:-}" ] && [ -r "$APP_DB_PASSWORD_FILE" ]; then
    APP_DB_PASSWORD=$(cat "$APP_DB_PASSWORD_FILE")
fi
if [ -n "${DATABASE_PASSWORD_FILE:-}" ] && [ -r "$DATABASE_PASSWORD_FILE" ]; then
    DATABASE_PASSWORD=$(cat "$DATABASE_PASSWORD_FILE")
fi

if [ -n "${APP_DB_USER:-}" ] && [ -n "${APP_DB_PASSWORD:-}" ]; then
    # Keep the database name Compose already targets (POSTGRES_DB may be custom); only the
    # credentials and host are replaced. Fall back to POSTGRES_DB, then the default.
    db_name="${POSTGRES_DB:-}"
    case "${DATABASE_URL:-}" in
        *://*/*)
            candidate="${DATABASE_URL##*/}"
            candidate="${candidate%%\?*}"
            [ -n "$candidate" ] && db_name="$candidate"
            ;;
        *)
            ;;
    esac
    [ -n "$db_name" ] || db_name="imovel"

    # Keep the file's value raw for callers that read the environment; only the URL component
    # is percent-encoded so ``p%40ss`` means the same value in both places.
    encoded_password=$(
        python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' \
            "$APP_DB_PASSWORD"
    )
    DATABASE_URL="postgresql+psycopg://${APP_DB_USER}:${encoded_password}@${DB_HOST:-db}:${DB_PORT:-5432}/${db_name}"
    export DATABASE_URL
elif [ -n "${DATABASE_PASSWORD:-}" ] && [ -n "${DATABASE_URL:-}" ]; then
    # Compose builds DATABASE_URL without a password and passes the raw bootstrap password
    # separately. Inject it percent-encoded so ``@``, ``:``, ``/`` and ``%`` work without
    # manual escaping (the database and host stay exactly as Compose configured them).
    DATABASE_URL=$(
        python3 - "$DATABASE_URL" "$DATABASE_PASSWORD" <<'PY'
import sys
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

url, password = sys.argv[1], sys.argv[2]
try:
    parts = make_url(url, keep_blank_values=True)
except ArgumentError:
    print(url)
else:
    print(parts.set(password=password).render_as_string(hide_password=False) if parts.username else url)
PY
    )
    export DATABASE_URL
fi

exec "$@"
