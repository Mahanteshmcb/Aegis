#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$ROOT"
docker compose \
  --project-name aegis-customer \
  --env-file .env.customer \
  -f docker-compose.yml \
  -f deploy/compose.local.yml \
  -f deploy/compose.customer.yml \
  up --detach --wait
printf 'Aegis is running at https://aegis.localhost\n'
