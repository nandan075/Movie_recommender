#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# -ne 3 ]]; then
    echo "Usage: bash scripts/demo_backup.sh {export-catalogue|restore-catalogue|backup|restore} PG_CONTAINER BACKUP_DIR" >&2
    exit 2
fi

operation="$1"
container="$2"
directory="$3"
archive="$directory/database.dump"

pg() {
    docker exec -i "$container" sh -ec 'exec "$@" -U "$POSTGRES_USER" -d "$POSTGRES_DB"' pg "$@"
}

verify_archive() {
    local actual expected
    actual="$(sha256sum < "$archive")"
    read -r expected < "$directory/checksum"
    if [[ "$actual" != "$expected  -" ]]; then
        echo "Database archive checksum mismatch" >&2
        exit 1
    fi
}

require_restore_target() {
    local label
    label="$(docker inspect --type container --format \
        '{{ index .Config.Labels "com.docker.compose.project" }}:{{ index .Config.Labels "com.docker.compose.service" }}' \
        "$container")"
    if [[ "$label" != cinematch-phase4:db && "$label" != cinematch-phase4-recovery:db && "$label" != cinematch-phase4-cloud:db ]]; then
        echo "Restore requires a CineMatch demo or recovery PostgreSQL container" >&2
        exit 1
    fi
}

case "$operation" in
    export-catalogue|backup)
        mkdir -m 700 -- "$directory"
        options=(--format=custom --no-owner --no-acl)
        if [[ "$operation" == export-catalogue ]]; then
            options+=(
                --data-only --strict-names
                --table='public."CatalogSnapshot"' --table='public."Genre"'
                --table='public."Movie"' --table='public."ExternalMovieId"' --table='public."MovieGenre"'
            )
        fi
        pg pg_dump "${options[@]}" < /dev/null > "$archive"
        sha256sum < "$archive" | cut -d ' ' -f 1 > "$directory/checksum"
        printf '%s\n' "$operation" > "$directory/complete"
        ;;
    restore-catalogue)
        require_restore_target
        verify_archive
        [[ "$(cat "$directory/complete")" == export-catalogue ]]
        pg psql -X -v ON_ERROR_STOP=1 <<'SQL'
DO $$
BEGIN
    IF EXISTS (SELECT FROM "CatalogSnapshot")
       OR EXISTS (SELECT FROM "Genre")
       OR EXISTS (SELECT FROM "Movie")
       OR EXISTS (SELECT FROM "ExternalMovieId")
       OR EXISTS (SELECT FROM "MovieGenre")
       OR EXISTS (SELECT FROM "User") THEN
        RAISE EXCEPTION 'Catalogue restore requires a migrated, empty demo database';
    END IF;
END $$;
SQL
        pg pg_restore --data-only --schema=public --strict-names \
            --table=CatalogSnapshot --table=Genre --table=Movie --table=ExternalMovieId --table=MovieGenre \
            --exit-on-error --no-owner --no-acl --single-transaction < "$archive"
        pg psql -X -v ON_ERROR_STOP=1 <<'SQL'
SELECT setval(pg_get_serial_sequence('"Movie"', 'id'), max(id)) FROM "Movie";
SELECT setval(pg_get_serial_sequence('"Genre"', 'id'), max(id)) FROM "Genre";
ANALYZE;
SQL
        ;;
    restore)
        require_restore_target
        verify_archive
        [[ "$(cat "$directory/complete")" == backup ]]
        # A full restore recreates the schema and history. Restore to an unmigrated database.
        pg psql -X -v ON_ERROR_STOP=1 <<'SQL'
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON c.relnamespace = n.oid
               WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'S', 'v', 'm', 'f')) THEN
        RAISE EXCEPTION 'Full restore requires an empty, unmigrated database';
    END IF;
END $$;
SQL
        pg pg_restore --exit-on-error --no-owner --no-acl --single-transaction < "$archive"
        pg psql -X -v ON_ERROR_STOP=1 -c 'ANALYZE' < /dev/null
        ;;
    *)
        echo "Unknown database archive operation" >&2
        exit 2
        ;;
esac
