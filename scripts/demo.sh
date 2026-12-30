#!/usr/bin/env bash
set -euo pipefail

project=cinematch-phase4
extra_flags=()
config_flags=(--files)
if [[ "${1:-}" == --cloud-pilot ]]; then
    shift
    project=cinematch-phase4-cloud
    extra_flags=(-f infrastructure/compose.cloud-pilot.yml)
    config_flags+=(--model-path "${CINEMATCH_CLOUD_MODEL_DIR:?use scripts/cloud.sh}")
    if [[ "${2:-}" != up && "${2:-}" != warm && "${2:-}" != status ]]; then
        config_flags=("${config_flags[@]:1}")
    fi
fi

if [[ $# -ne 2 ]]; then
    echo "Usage: bash scripts/demo.sh PRIVATE_ENV {config|build|prepare-db|up|warm|status|stop}" >&2
    exit 2
fi

env_file="$(realpath -e -- "$1")"
cd "$(dirname -- "$0")/.."
compose=(
    docker compose --env-file "$env_file" -p "$project"
    -f docker-compose.yml -f infrastructure/compose.production.yml -f infrastructure/compose.demo.yml
    "${extra_flags[@]}"
)

values="$("${compose[@]}" config --format json | python3 scripts/demo_config.py "${config_flags[@]}")"
origin="$(head -n 1 <<< "$values")"
certificate="$(tail -n 1 <<< "$values")"

model_ready() {
    "${compose[@]}" exec -T ml python -c '
import json
from urllib.request import urlopen

with urlopen("http://127.0.0.1:8000/health/ready", timeout=8) as response:
    data = json.load(response)
    if data.get("version") != "cinematch-08-ecc3331475380f9d":
        raise SystemExit("Unexpected inference model version")
    print("Model ready:", data["version"])
'
}

api_ready() {
    curl --fail --silent --show-error --max-time 10 --noproxy localhost \
        --cacert "$certificate" "$origin/api/v1/health/ready"
    printf '\n'
}

catalogue_ready() {
    "${compose[@]}" exec -T db sh -ec 'exec psql -X -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
DO $$
BEGIN
    IF (SELECT count(*) FROM "Movie" WHERE available) <> 1538596
       OR (SELECT count(*) FROM "CatalogSnapshot") <> 1
       OR NOT EXISTS (
          SELECT FROM "CatalogSnapshot" WHERE "verifiedRows" = 1538596
            AND "catalogueSha256" = '6e43ae89f7ab176d423da79c92c44c6b87ae0854ff55871a004c44371047ab7f'
            AND "preprocessingSha256" = '90847b4e36d41019b63679de703c24ed38854c23ef5575f8c3f920392998b68d'
       )
    THEN
        RAISE EXCEPTION 'Expected the complete frozen CineMatch catalogue';
    END IF;
END $$;
SQL
}

case "$2" in
    config)
        printf 'Validated %s using the private demo configuration\n' "$origin"
        ;;
    build)
        "${compose[@]}" build backend frontend ml
        ;;
    prepare-db)
        "${compose[@]}" up -d --no-build --wait --wait-timeout 120 db
        "${compose[@]}" run --rm --no-deps backend npm run migrate
        ;;
    up)
        "${compose[@]}" up -d --no-build --wait --wait-timeout 120 db redis
        catalogue_ready
        "${compose[@]}" up -d --no-build --wait --wait-timeout 480 ml
        model_ready
        "${compose[@]}" up -d --no-build --wait --wait-timeout 120 backend frontend proxy
        api_ready
        printf 'CineMatch is ready at %s\n' "$origin"
        ;;
    warm)
        "${compose[@]}" up -d --no-build --wait --wait-timeout 480 ml
        model_ready
        ;;
    status)
        "${compose[@]}" ps
        model_ready
        api_ready
        ;;
    stop)
        "${compose[@]}" stop
        ;;
    *)
        echo "Unknown demo operation" >&2
        exit 2
        ;;
esac
