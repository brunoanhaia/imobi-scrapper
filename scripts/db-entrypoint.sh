#!/bin/sh
# Postgres entrypoint wrapper:
#   1. generates the bootstrap/app passwords on first start (no .env secrets);
#   2. starts the official entrypoint;
#   3. waits for the server and applies the passwords/role from the secret volume;
#   4. publishes a readiness marker so the app only starts after the rotation.
set -eu

SECRETS_DIR="${SECRETS_DIR:-/run/secrets}"
APP_USER="${APP_DB_USER:-imovel_app}"
APP_UID="${APP_UID:-10001}"
APP_GID="${APP_GID:-10001}"

mkdir -p "$SECRETS_DIR"
umask 077

generate() {
    # 48 random bytes -> 64 URL-safe base64 characters (no padding).
    head -c 48 /dev/urandom | base64 | tr -d '\n' | tr '+/' '-_' | cut -c1-64
}

[ -s "$SECRETS_DIR/postgres_password" ] || generate > "$SECRETS_DIR/postgres_password"
[ -s "$SECRETS_DIR/app_db_password" ] || generate > "$SECRETS_DIR/app_db_password"
chmod 600 "$SECRETS_DIR/postgres_password" "$SECRETS_DIR/app_db_password"
# The unprivileged app user (UID 10001 in the image) must read its own password file.
chown "$APP_UID:$APP_GID" "$SECRETS_DIR/app_db_password" 2>/dev/null || true
rm -f "$SECRETS_DIR/db_ready"

unset POSTGRES_PASSWORD
export POSTGRES_PASSWORD_FILE="$SECRETS_DIR/postgres_password"

ENTRYPOINT="${DOCKER_ENTRYPOINT:-/usr/local/bin/docker-entrypoint.sh}"
"$ENTRYPOINT" "$@" &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || true' TERM INT

wait_ready() {
    stable=0
    while [ "$stable" -lt 2 ]; do
        if pg_isready -h /var/run/postgresql -U "${POSTGRES_USER:-postgres}" \
            -d "${POSTGRES_DB:-postgres}" >/dev/null 2>&1; then
            stable=$((stable + 1))
        else
            stable=0
        fi
        kill -0 "$pid" 2>/dev/null || return 1
        sleep 1
    done
    return 0
}

if ! wait_ready; then
    wait "$pid"
    exit $?
fi

sql_file=$(mktemp)
trap 'rm -f "$sql_file"; kill -TERM "$pid" 2>/dev/null || true' EXIT TERM INT
{
    printf "\\set bootstrap_password '%s'\n" "$(cat "$SECRETS_DIR/postgres_password")"
    printf "\\set app_password '%s'\n" "$(cat "$SECRETS_DIR/app_db_password")"
    cat "${DB_ROTATE_SQL:-/app/db-rotate.sql}"
} > "$sql_file"

psql -h /var/run/postgresql -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-postgres}" \
    -v ON_ERROR_STOP=1 \
    -v bootstrap_user="${POSTGRES_USER:-postgres}" \
    -v app_user="$APP_USER" \
    -v db_name="${POSTGRES_DB:-postgres}" \
    -f "$sql_file"

rm -f "$sql_file"
: > "$SECRETS_DIR/db_ready"
chmod 600 "$SECRETS_DIR/db_ready"

wait "$pid"
