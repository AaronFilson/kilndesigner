#!/usr/bin/env bash
# Restore a custom-format Postgres backup into the running Compose stack safely.
#
# Usage:
#   scripts/db_restore.sh path/to/backup.dump
#   scripts/db_restore.sh --yes path/to/backup.dump
#   scripts/db_restore.sh --yes --skip-pre-backup path/to/backup.dump

set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
  cat >&2 <<'EOF'
Usage: scripts/db_restore.sh [--yes] [--skip-pre-backup] BACKUP_FILE

Restore a pg_dump custom-format archive (.dump) into the Compose `postgres` service.
Takes a pre-restore safety backup first unless --skip-pre-backup is supplied.
Requires interactive confirmation or --yes before modifying the database.
EOF
}

confirmed=false
skip_pre_backup=false
backup_file=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    -y|--yes)
      confirmed=true
      shift
      ;;
    --skip-pre-backup)
      skip_pre_backup=true
      shift
      ;;
    --)
      shift
      break
      ;;
    -*)
      echo "error: unknown option: $1" >&2
      usage
      exit 2
      ;;
    *)
      if [[ -n "$backup_file" ]]; then
        echo "error: multiple backup paths provided" >&2
        usage
        exit 2
      fi
      backup_file=$1
      shift
      ;;
  esac
done

if [[ -z "$backup_file" && $# -eq 1 ]]; then
  backup_file=$1
  shift
fi

if [[ $# -gt 0 || -z "$backup_file" ]]; then
  echo "error: BACKUP_FILE is required" >&2
  usage
  exit 2
fi

if [[ ! -f "$backup_file" || ! -s "$backup_file" ]]; then
  echo "error: backup file does not exist or is empty: ${backup_file}" >&2
  exit 1
fi

pg_user=${POSTGRES_USER:-kilndesigner}
pg_db=${POSTGRES_DB:-kilndesigner}

if ! docker compose exec -T postgres pg_isready -h 127.0.0.1 -U "$pg_user" -d "$pg_db" >/dev/null; then
  echo "error: postgres service is not ready" >&2
  exit 1
fi

if [[ "$confirmed" != true ]]; then
  if [[ ! -t 0 ]]; then
    echo "error: non-interactive restore requires --yes" >&2
    exit 2
  fi
  printf "This will replace data in database '%s' from '%s'.\n" "$pg_db" "$backup_file" >&2
  printf "Type RESTORE to continue: " >&2
  read -r reply
  if [[ "$reply" != "RESTORE" ]]; then
    echo "Aborted; database was not modified." >&2
    exit 1
  fi
fi

if [[ "$skip_pre_backup" != true ]]; then
  timestamp=$(date -u +"%Y%m%dT%H%M%SZ")
  safety_path="backups/pre-restore-${timestamp}.dump"
  echo "Creating safety pre-restore backup at ${safety_path}..."
  bash scripts/db_backup.sh "$safety_path"
fi

docker compose exec -T postgres pg_restore \
  --clean \
  --if-exists \
  --no-owner \
  -U "$pg_user" \
  -d "$pg_db" < "$backup_file"

echo "Database '${pg_db}' restored from ${backup_file}."
