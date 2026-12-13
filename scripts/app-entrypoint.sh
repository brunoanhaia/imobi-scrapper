#!/bin/sh
# Container entrypoint: use the least-privilege database role when APP_DB_* is configured.
# Existing deployments that do not set APP_DB_USER/APP_DB_PASSWORD keep the DATABASE_URL
# supplied by Compose (the bootstrap superuser), so the upgrade is backward compatible.
set -eu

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
    esac
    [ -n "$db_name" ] || db_name="imovel"

    # APP_DB_PASSWORD stays raw for the init script; only the URL component is percent-encoded
    # so a password like ``p%40ss`` means the same value in both places.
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
from urllib.parse import quote, urlsplit, urlunsplit

url, password = sys.argv[1], sys.argv[2]
parts = urlsplit(url)
user = parts.username or ""
if not user:
    print(url)
    raise SystemExit(0)
hostpart = parts.netloc.rsplit("@", 1)[-1]
netloc = f"{user}:{quote(password, safe='')}@{hostpart}"
print(urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment)))
PY
    )
    export DATABASE_URL
fi

exec "$@"
