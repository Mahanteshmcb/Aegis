#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$ROOT"
PROJECT="aegis-customer"
ENV_FILE="$ROOT/.env.customer"
BACKUP_DIR="$ROOT/customer-data/backups"
WORK_DIR="/tmp/aegis-backup-work"

compose() {
  env -u DATABASE_URL docker compose \
    --progress plain \
    --project-name "$PROJECT" \
    --env-file "$ENV_FILE" \
    -f docker-compose.yml \
    -f deploy/compose.local.yml \
    -f deploy/compose.customer.yml \
    "$@"
}

if [[ ! -f "$ENV_FILE" ]]; then
  printf 'Aegis has not been installed; there is no database to restore.\n' >&2
  exit 1
fi
backup_path="${1:-}"
if [[ -z "$backup_path" ]]; then
  read -r -p "Full path to the encrypted Aegis backup: " backup_path
fi
backup_path="$(cd -- "$(dirname -- "$backup_path")" && pwd -P)/$(basename -- "$backup_path")"
case "$backup_path" in
  "$BACKUP_DIR"/*.aegisbackup) ;;
  *)
    printf 'Select an .aegisbackup file from customer-data/backups.\n' >&2
    exit 1
    ;;
esac
if [[ ! -f "$backup_path" ]]; then
  printf 'The selected backup file does not exist.\n' >&2
  exit 1
fi

if [[ "${2:-}" != "--confirmed" ]]; then
  read -r -p "This replaces the current database after creating a safety backup. Type RESTORE to continue: " confirmation
  if [[ "$confirmation" != "RESTORE" ]]; then
    printf 'Restore was cancelled; the current database was not changed.\n' >&2
    exit 1
  fi
fi
read -r -s -p "Backup password: " passphrase
printf '\n'
read -r -s -p "Confirm backup password: " password_confirmation
printf '\n'
if [[ "$passphrase" != "$password_confirmation" ]]; then
  unset passphrase password_confirmation
  printf 'The backup passwords did not match.\n' >&2
  exit 1
fi
unset password_confirmation
if [[ ${#passphrase} -lt 16 || ${#passphrase} -gt 1024 ]]; then
  unset passphrase
  printf 'Use a backup password between 16 and 1024 characters.\n' >&2
  exit 1
fi

backup_id="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
staged_path="$WORK_DIR/$backup_id.aegisbackup"
restored_path="$WORK_DIR/$backup_id.dump"
safety_staged_path="$WORK_DIR/$backup_id-safety.aegisbackup"
safety_restore_path="$WORK_DIR/$backup_id-safety.dump"
services_stopped=0
succeeded=0
safety_path=""

cleanup() {
  exit_code=$?
  if docker compose version >/dev/null 2>&1; then
    if ! compose exec -T postgres sh -c "rm -f '$staged_path' '$restored_path' '$safety_staged_path' '$safety_restore_path' '$staged_path.partial' '$restored_path.partial' '$safety_restore_path.partial'"; then
      printf 'Warning: could not remove temporary restore data from the Docker volume.\n' >&2
    fi
  fi
  unset passphrase
  if [[ "$services_stopped" -eq 1 ]]; then
    if ! compose up --detach --wait --wait-timeout 300; then
      printf 'Aegis services did not become healthy after the restore operation.\n' >&2
      exit_code=1
    elif [[ "$succeeded" -eq 1 ]]; then
      printf '[AEGIS_PROGRESS:100] Selected database backup restored\n'
    fi
  fi
  exit "$exit_code"
}
trap cleanup EXIT

compose up --detach --wait postgres
compose exec -T postgres sh -c "mkdir -p $WORK_DIR && chown 70:70 $WORK_DIR && chmod 700 $WORK_DIR"
compose cp "$backup_path" "postgres:$staged_path"
compose exec -T postgres chown 70:70 "$staged_path"
compose exec -T postgres chmod 600 "$staged_path"
printf '[AEGIS_PROGRESS:25] Verifying and decrypting the selected backup\n'
printf '%s\n' "$passphrase" | compose run --rm --no-deps -T backup decrypt "$staged_path" "$restored_path"

printf '[AEGIS_PROGRESS:45] Creating a safety backup of the current database\n'
printf '%s\n%s\n' "$passphrase" "$passphrase" | "$ROOT/backup.sh" before-restore
shopt -s nullglob
safety_files=("$BACKUP_DIR"/aegis-before-restore-*.aegisbackup)
if [[ ${#safety_files[@]} -eq 0 ]]; then
  printf 'The pre-restore safety backup could not be located; the database was not changed.\n' >&2
  exit 1
fi
safety_path="$(ls -t "${safety_files[@]}" | head -n 1)"
compose cp "$safety_path" "postgres:$safety_staged_path"
compose exec -T postgres chown 70:70 "$safety_staged_path"
compose exec -T postgres chmod 600 "$safety_staged_path"
unset safety_files

printf '[AEGIS_PROGRESS:70] Stopping application services for database restore\n'
compose stop backend frontend edge
services_stopped=1
restore_command="pg_restore --clean --if-exists --no-owner --no-acl --exit-on-error --username=\"\$POSTGRES_USER\" --dbname=\"\$POSTGRES_DB\" '$restored_path'"
printf '[AEGIS_PROGRESS:82] Restoring the selected database\n'
if ! compose exec -T postgres sh -c "$restore_command"; then
  printf 'Restore failed; rolling the database back from the encrypted safety backup.\n' >&2
  printf '%s\n' "$passphrase" | compose run --rm --no-deps -T backup decrypt "$safety_staged_path" "$safety_restore_path"
  rollback_command="pg_restore --clean --if-exists --no-owner --no-acl --exit-on-error --username=\"\$POSTGRES_USER\" --dbname=\"\$POSTGRES_DB\" '$safety_restore_path'"
  if ! compose exec -T postgres sh -c "$rollback_command"; then
    printf 'Automatic rollback failed. The encrypted safety backup is at %s\n' "$safety_path" >&2
    exit 1
  fi
  printf 'The database was rolled back from %s\n' "$safety_path" >&2
  exit 1
fi
printf '[AEGIS_PROGRESS:90] Applying migrations for this package version\n'
compose run --rm --no-deps migrate

succeeded=1
printf 'Sign in using the credentials present in the restored backup.\n'
