#!/bin/sh
# Backup/restore of the Postgres database, executed inside the official postgres:16 image so
# pg_dump/pg_restore always match the server major version.
#
#   backup.sh backup   -> custom-format dump into $BACKUP_DIR and prune to $BACKUP_KEEP
#   backup.sh list     -> newest first
#   backup.sh restore FILE --yes
#   backup.sh loop     -> backup, then sleep $BACKUP_INTERVAL_SECONDS, forever
set -eu

# Prefer the least-privilege application role for dumps and restores: with ``--no-owner`` the
# objects created by pg_restore belong to the role that runs it, so restoring as the bootstrap
# superuser would leave the app role without access. Both variables are required, exactly like
# the app entrypoint; deployments without the app role keep using the current PGUSER.
if [ -n "${APP_DB_PASSWORD_FILE:-}" ] && [ -r "$APP_DB_PASSWORD_FILE" ]; then
    APP_DB_PASSWORD=$(cat "$APP_DB_PASSWORD_FILE")
fi
if [ -n "${APP_DB_USER:-}" ] && [ -n "${APP_DB_PASSWORD:-}" ]; then
    PGUSER="$APP_DB_USER"
    PGPASSWORD="$APP_DB_PASSWORD"
    export PGUSER PGPASSWORD
fi

DIR="${BACKUP_DIR:-/backups}"
KEEP="${BACKUP_KEEP:-7}"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
PREFIX="imovel-"
SUFFIX=".dump"

mkdir -p "$DIR"

do_backup() {
    # busybox date has no sub-second precision, so make the name unique explicitly:
    # the safety dump must never overwrite the file being restored.
    prune_after=1
    if [ "${1:-}" = "--no-prune" ]; then
        prune_after=0
    fi
    base="$DIR/${PREFIX}$(date -u +%Y%m%d-%H%M%S)"
    target="${base}${SUFFIX}"
    n=1
    while [ -e "$target" ]; do
        target="${base}-${n}${SUFFIX}"
        n=$((n + 1))
    done
    # Write to a sibling temp file and move atomically: an interrupted dump must never
    # look like a valid archive to the prune/restore paths.
    tmp="${target}.tmp.$$"
    if pg_dump --format=custom --no-owner --no-privileges --file "$tmp"; then
        if ! mv "$tmp" "$target"; then
            rm -f "$tmp"
            echo "backup failed: could not move $tmp" >&2
            return 1
        fi
    else
        rm -f "$tmp"
        echo "backup failed" >&2
        return 1
    fi
    echo "backup written to $target ($(du -h "$target" | cut -f1))"
    if [ "$prune_after" -eq 1 ]; then
        prune
    fi
}

prune() {
    keep="$KEEP"
    [ "$keep" -gt 0 ] 2>/dev/null || return 0
    ls -1t "$DIR"/${PREFIX}*${SUFFIX} 2>/dev/null | tail -n +$((keep + 1)) | while read -r old; do
        rm -f "$old" && echo "pruned $old"
    done
}

case "${1:-backup}" in
    backup)
        do_backup
        ;;
    list)
        ls -1t "$DIR"/${PREFIX}*${SUFFIX} 2>/dev/null | while read -r f; do
            printf '%s  %8s  %s\n' "$(date -r "$f" '+%d/%m/%Y %H:%M')" "$(du -h "$f" | cut -f1)" "$f"
        done
        ;;
    restore)
        file="${2:-}"
        confirm="${3:-}"
        if [ -z "$file" ]; then
            echo "usage: backup.sh restore FILE --yes" >&2
            exit 2
        fi
        if [ "$confirm" != "--yes" ]; then
            echo "restore replaces the live database; pass --yes to confirm" >&2
            exit 2
        fi
        [ -f "$file" ] || { echo "backup not found: $file" >&2; exit 2; }
        echo "safety backup before restore:"
        do_backup --no-prune
        # Decode first: a truncated archive must never reach the transaction.
        sql=$(mktemp "$DIR/.restore.XXXXXX")
        trap 'rm -f "$sql"' EXIT
        pg_restore --clean --if-exists --no-owner --no-privileges --file "$sql" "$file"
        psql -X --dbname "$PGDATABASE" -v ON_ERROR_STOP=1 -c \
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()" >/dev/null
        # Older dumps omit newer tables, so replace the entire schema atomically.
        psql -X --dbname "$PGDATABASE" -v ON_ERROR_STOP=1 --single-transaction \
            -c "DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public" -f "$sql" >/dev/null
        echo "restored $file"
        prune
        ;;
    loop)
        trap 'exit 0' TERM INT
        while :; do
            do_backup || echo "backup failed" >&2
            sleep "$INTERVAL" & wait $! || true
        done
        ;;
    *)
        echo "unknown command: $1" >&2
        exit 2
        ;;
esac
