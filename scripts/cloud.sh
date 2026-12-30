#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# -lt 4 || $# -gt 5 ]]; then
    echo "Usage: bash scripts/cloud.sh ENV PLATFORM CACHE {config|build|stage|init-db|up|status|stop} [DRIVE_CONFIG]" >&2
    exit 2
fi

env_file="$(realpath -e -- "$1")"
target="$2"
cache="$(realpath -e -- "$3")"
action="$4"
drive_config=""
if [[ $# -eq 5 ]]; then
    drive_config="$(realpath -e -- "$5")"
fi
cd "$(dirname -- "$0")/.."
python="${CINEMATCH_DRIVE_PYTHON:-python3}"
export CINEMATCH_CLOUD_MODEL_DIR="$cache/model/current"
export DOCKER_DEFAULT_PLATFORM="$target"

demo() {
    bash scripts/demo.sh --cloud-pilot "$env_file" "$@"
}

if [[ "$action" == stop || "$action" == status ]]; then
    demo "$action"
    exit
fi

engine="$(docker info --format '{{.OSType}} {{.Architecture}}')"
read -r engine_os engine_arch <<< "$engine"
free=20
if [[ "$action" == up ]]; then free=8; fi
"$python" -m scripts.cloud_preflight "$target" "$engine_os" "$engine_arch" "$cache" --min-free "$free"
demo config

case "$action" in
    config|build)
        if [[ "$action" == build ]]; then demo build; fi
        ;;
    stage)
        if [[ -z "$drive_config" ]]; then
            echo "Approved private Drive configuration required for staging" >&2
            exit 2
        fi
        "$python" -m scripts.drive_artifacts fetch "$drive_config" model "$cache/model"
        "$python" -m scripts.drive_artifacts fetch "$drive_config" catalogue "$cache/catalogue"
        ;;
    init-db)
        demo prepare-db
        bash scripts/demo_backup.sh restore-catalogue cinematch-phase4-cloud-db-1 "$cache/catalogue/current"
        ;;
    up)
        if [[ -n "$drive_config" ]]; then
            "$python" -m scripts.drive_artifacts fetch "$drive_config" model "$cache/model"
        else
            "$python" -m scripts.drive_artifacts verify-model "$CINEMATCH_CLOUD_MODEL_DIR"
        fi
        demo up
        ;;
    *)
        echo "Unknown cloud pilot operation" >&2
        exit 2
        ;;
esac
