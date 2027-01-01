# Production Deployment Guide

Kilndesigner deploys as the self-hosted `compose.yaml` stack with the `compose.prod.yaml`
production override on a single Linux / EC2 host (see [ADR 0011](adr/0011-hosted-on-one-ec2-instance.md)).

## Architecture

```text
Internet (80/443 TLS)
  └── caddy (caddy:2-alpine, deploy/Caddyfile)
        └── web:8080 (nginx static dist + /api proxy)
              └── api:8000 (FastAPI)
                    ├── postgres (internal network only)
                    ├── valkey   (internal network only)
                    └── worker   (arq background jobs)
```

- `compose.prod.yaml` clears host-published ports (`!reset []`) on `postgres`, `valkey`, and `web`
  so only Caddy listens on ports `80` and `443`.
- Caddy provisions and renews Let's Encrypt TLS certificates automatically when
  `KILNDESIGNER_DOMAIN` resolves to the instance's public IP.

## Prerequisites

- Docker Engine 25+ with Docker Compose v2 (`docker compose version`)
- DNS `A` (and optional `AAAA`) record pointing your domain to the host
- Security group / firewall allowing inbound TCP `80`, `443` (and UDP `443` for HTTP/3); manage the
  host via AWS SSM Session Manager or restricted SSH

## Configuration

Create a `.env` file in the repository root (if running on a small instance, start from
`small-machine.env`):

```dotenv
KILNDESIGNER_DOMAIN=kiln.example.com
# Require email/password sign-in when hosting on a public domain (defaults to false for local single-user use):
KILNDESIGNER_AUTH_REQUIRED=true
# Optional small-instance worker caps (see small-machine.env):
# KILNDESIGNER_WORKER_JOBS=1
# KILNDESIGNER_WORKER_CPUS=1.5
# KILNDESIGNER_WORKER_MEMORY=2g
```

For local TLS smoke testing without public DNS, omit `KILNDESIGNER_DOMAIN` (defaults to `localhost`
with Caddy's internal CA).

## Starting and Verifying

Build and start all services:

```bash
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
```

Check container health and logs:

```bash
docker compose -f compose.yaml -f compose.prod.yaml ps
docker compose -f compose.yaml -f compose.prod.yaml logs --tail=50 caddy web api
```

Confirm Postgres and Valkey have no host port bindings:

```bash
docker compose -f compose.yaml -f compose.prod.yaml port postgres 5432 || true
docker compose -f compose.yaml -f compose.prod.yaml port valkey 6379 || true
```

## Backups and Rehearsed Restores

Create an atomic compressed Postgres archive (custom `pg_dump -Fc` format):

```bash
./scripts/db_backup.sh
# Or specify an explicit output file:
./scripts/db_backup.sh /var/backups/kilndesigner/manual.dump
```

Copy backups off-host (e.g. nightly cron / systemd timer syncing `backups/` to S3):

```bash
aws s3 sync ./backups s3://your-kilndesigner-backups/postgres/
```

Restore a backup safely (takes a pre-restore safety snapshot automatically and requires either
interactive `RESTORE` confirmation or `--yes`):

```bash
./scripts/db_restore.sh backups/kilndesigner-20261201T000000Z.dump
# Non-interactive (CI / runbook):
./scripts/db_restore.sh --yes backups/kilndesigner-20261201T000000Z.dump
```

## Updating and Rollback

Pull the approved revision, rebuild, and let `migrate` run before `api` and `worker` restart:

```bash
git fetch origin
git checkout <commit-or-tag>
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
```

If a deploy fails health checks, check out the previous good tag, re-run `up -d --build`, and
restore the pre-deploy database snapshot with `scripts/db_restore.sh` if a schema migration must be
reverted.
