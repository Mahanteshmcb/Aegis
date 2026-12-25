#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$ROOT"
printf '[AEGIS_PROGRESS:10] Starting Aegis services\n'
env -u DATABASE_URL docker compose \
  --progress plain \
  --project-name aegis-customer \
  --env-file .env.customer \
  -f docker-compose.yml \
  -f deploy/compose.local.yml \
  -f deploy/compose.customer.yml \
  up --detach --wait
printf '[AEGIS_PROGRESS:100] Aegis is ready\n'
printf 'Aegis is running at https://aegis.localhost\n'
