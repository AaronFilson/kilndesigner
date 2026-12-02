#!/usr/bin/env bash
# Create a compressed custom-format Postgres backup from the running Compose stack.
#
# Usage:
#   scripts/db_backup.sh                  # writes backups/kilndesigner-<UTC>.dump
#   scripts/db_backup.sh path/to/out.dump # writes to explicit output path

set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
  cat >&2 <<'EOF'
Usage: scripts/db_backup.sh [OUTPUT_PATH]

Dump the Kilndesigner Postgres database via `docker compose exec -T postgres pg_dump -Fc`.
When OUTPUT_PATH is omitted, writes to backups/kilndesigner-<YYYYMMDDTHHMMSSZ>.dump
(or $KILNDESIGNER_BACKUP_DIR).
EOF
}

if [[ ${1:-} == "-h" || ${1:-} == "--help" ]]; then
  usage
  exit 0
fi

if [[ $# -gt 1 ]]; then
  echo "error: expected at most one output path argument" >&2
  usage
  exit 2
fi

pg_user=${POSTGRES_USER:-kilndesigner}
pg_db=${POSTGRES_DB:-kilndesigner}
backup_dir=${KILNDESIGNER_BACKUP_DIR:-backups}

if [[ $# -eq 1 ]]; then
  output_path=$1
else
  timestamp=$(date -u +"%Y%m%dT%H%M%SZ")
  output_path="${backup_dir}/kilndesigner-${timestamp}.dump"
fi

mkdir -p "$(dirname "$output_path")"
tmp_path="${output_path}.tmp"
cleanup() {
  rm -f "$tmp_path"
}
trap cleanup EXIT

if ! docker compose exec -T postgres pg_isready -h 127.0.0.1 -U "$pg_user" -d "$pg_db" >/dev/null; then
  echo "error: postgres service is not ready" >&2
  exit 1
fi

docker compose exec -T postgres pg_dump -Fc --no-owner -U "$pg_user" -d "$pg_db" > "$tmp_path"

if [[ ! -s "$tmp_path" ]]; then
  echo "error: backup output was empty" >&2
  exit 1
fi

mv -f "$tmp_path" "$output_path"
trap - EXIT
echo "Backup written to ${output_path}"
