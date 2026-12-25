#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$ROOT"

if [[ -f "$ROOT/.env.customer" ]]; then
  if grep -Eq '^AEGIS_BOOTSTRAP_ADMIN_(EMAIL|PASSWORD)=.+' "$ROOT/.env.customer"; then
    printf '[AEGIS_PROGRESS:5] Continuing incomplete first-time setup; no existing application database needs a backup\n'
  else
    printf '[AEGIS_PROGRESS:5] Creating a safety backup before updating\n'
    ./backup.sh
  fi
fi

exec ./install.sh
