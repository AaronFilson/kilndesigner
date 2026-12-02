#!/usr/bin/env bash
# Startup entrypoint for Kilndesigner on Google Cloud Run (docs/CLOUD_RUN.md).
# Runs Alembic migrations (tolerating cold serverless Postgres wake-up), then
# launches Uvicorn serving both the FastAPI API and the built Vite client.
set -euo pipefail

if [ "${KILNDESIGNER_SKIP_MIGRATE:-0}" != "1" ]; then
  attempt=1
  max_attempts=3
  until kilndesigner-migrate; do
    if [ "$attempt" -ge "$max_attempts" ]; then
      echo "kilndesigner-migrate failed after ${max_attempts} attempts" >&2
      exit 1
    fi
    echo "kilndesigner-migrate attempt ${attempt} failed; retrying in 2s..." >&2
    attempt=$((attempt + 1))
    sleep 2
  done
fi

exec uvicorn kilndesigner_api.main:create_app \
  --factory \
  --host 0.0.0.0 \
  --port "${PORT:-8080}" \
  --proxy-headers \
  --forwarded-allow-ips="*"
