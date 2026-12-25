#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$ROOT"
PROJECT="aegis-customer"
ENV_FILE="$ROOT/.env.customer"
BACKUP_DIR="$ROOT/customer-data/backups"
WORK_DIR="/tmp/aegis-backup-work"
umask 077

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
  printf 'Aegis has not been installed; there is no customer database to back up.\n' >&2
  exit 1
fi
if ! command -v docker >/dev/null 2>&1; then
  printf 'Docker is required to create a database backup.\n' >&2
  exit 1
fi

if [[ -z "${1:-}" ]]; then
  read -r -p "Backup name (for example, before-update): " backup_name
else
  backup_name="$1"
fi
safe_name="$(printf '%s' "$backup_name" | tr -cs 'A-Za-z0-9._@ -' '-' | tr ' ' '-' | sed -e 's/^[.-]*//' -e 's/[.-]*$//')"
if [[ -z "$safe_name" ]]; then
  printf 'Enter a backup name containing letters or numbers.\n' >&2
  exit 1
fi
safe_name="${safe_name:0:48}"

read -r -s -p "Backup password (at least 16 characters): " passphrase
printf '\n'
read -r -s -p "Confirm backup password: " confirmation
printf '\n'
if [[ "$passphrase" != "$confirmation" ]]; then
  unset passphrase confirmation
  printf 'The backup passwords did not match.\n' >&2
  exit 1
fi
if [[ ${#passphrase} -lt 16 || ${#passphrase} -gt 1024 ]]; then
  unset passphrase confirmation
  printf 'Use a backup password between 16 and 1024 characters.\n' >&2
  exit 1
fi
unset confirmation

mkdir -p "$BACKUP_DIR"
chmod 700 "$ROOT/customer-data" "$BACKUP_DIR"
backup_id="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
timestamp="$(date -u +%Y%m%d-%H%M%S)"
backup_path="$BACKUP_DIR/aegis-$safe_name-$timestamp-$backup_id.aegisbackup"
raw_path="$WORK_DIR/$backup_id.dump"
encrypted_path="$WORK_DIR/$backup_id.aegisbackup"
backup_completed=0

cleanup() {
  exit_code=$?
  if [[ "$backup_completed" -eq 0 && -e "$backup_path" ]]; then
    if ! rm -f -- "$backup_path"; then
      printf 'Warning: could not remove the incomplete encrypted backup.\n' >&2
    fi
  fi
  if docker compose version >/dev/null 2>&1 && [[ -f "$ENV_FILE" ]]; then
    if ! compose exec -T postgres sh -c "rm -f '$raw_path' '$encrypted_path' '$raw_path.partial' '$encrypted_path.partial'"; then
      printf 'Warning: could not remove temporary backup data from the Docker volume.\n' >&2
    fi
  fi
  unset passphrase
  exit "$exit_code"
}
trap cleanup EXIT

printf '[AEGIS_PROGRESS:10] Preparing encrypted database backup\n'
compose build backup
compose up --detach --wait postgres
printf '[AEGIS_PROGRESS:40] Creating a consistent PostgreSQL snapshot\n'
compose exec -T postgres sh -c "mkdir -p $WORK_DIR && chown 70:70 $WORK_DIR && chmod 700 $WORK_DIR && umask 077 && pg_dump --no-password --format=custom --no-owner --no-acl --username=\"\$POSTGRES_USER\" \"\$POSTGRES_DB\" > '$raw_path' && chown 70:70 '$raw_path' && chmod 600 '$raw_path'"
printf '[AEGIS_PROGRESS:65] Encrypting backup with AES-256-GCM\n'
printf '%s\n' "$passphrase" | compose run --rm --no-deps -T backup encrypt "$raw_path" "$encrypted_path"
unset passphrase
printf '[AEGIS_PROGRESS:85] Saving encrypted backup\n'
compose cp "postgres:$encrypted_path" "$backup_path"
if stat -c%s "$backup_path" >/dev/null 2>&1; then
  backup_size="$(stat -c%s "$backup_path")"
else
  backup_size="$(stat -f%z "$backup_path")"
fi
if [[ ! -s "$backup_path" || "$backup_size" -le 52 ]]; then
  printf 'The encrypted database backup is empty or incomplete.\n' >&2
  exit 1
fi
chmod 600 "$backup_path"
backup_completed=1

shopt -s nullglob
legacy_backups=("$BACKUP_DIR"/aegis-db-*.dump)
for legacy_backup in "${legacy_backups[@]}"; do
  legacy_name="$(basename "$legacy_backup")"
  if [[ ! "$legacy_name" =~ ^aegis-db-[0-9]{8}-[0-9]{6}-[a-f0-9]{32}\.dump$ ]]; then
    printf 'Warning: legacy plaintext backup has an unrecognized name and was left untouched: %s\n' "$legacy_name" >&2
    continue
  fi
  encrypted_name="${legacy_name%.dump}.aegisbackup"
  if [[ -e "$BACKUP_DIR/$encrypted_name" ]]; then
    rm -f -- "$BACKUP_DIR/$encrypted_name"
  fi
  legacy_id="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
  legacy_source="$WORK_DIR/$legacy_id.dump"
  legacy_encrypted="$WORK_DIR/$legacy_id.aegisbackup"
  if compose cp "$legacy_backup" "postgres:$legacy_source" &&
    compose exec -T postgres chown 70:70 "$legacy_source" &&
    compose exec -T postgres chmod 600 "$legacy_source" &&
    printf '%s\n' "$passphrase" | compose run --rm --no-deps -T backup encrypt "$legacy_source" "$legacy_encrypted" &&
    compose cp "postgres:$legacy_encrypted" "$BACKUP_DIR/$encrypted_name"; then
    if [[ -s "$BACKUP_DIR/$encrypted_name" ]] && [[ $(stat -c%s "$BACKUP_DIR/$encrypted_name" 2>/dev/null || stat -f%z "$BACKUP_DIR/$encrypted_name") -gt 52 ]]; then
      chmod 600 "$BACKUP_DIR/$encrypted_name"
      touch -r "$legacy_backup" "$BACKUP_DIR/$encrypted_name"
      if rm -f -- "$legacy_backup"; then
        printf 'Encrypted legacy backup: %s\n' "$encrypted_name"
      else
        printf 'Warning: encrypted backup was created, but plaintext backup remains: %s\n' "$legacy_backup" >&2
      fi
    else
      printf 'Warning: legacy plaintext backup remains unencrypted: %s\n' "$legacy_backup" >&2
    fi
  else
    printf 'Warning: legacy plaintext backup remains unencrypted: %s\n' "$legacy_backup" >&2
  fi
  if stat -c%s "$BACKUP_DIR/$encrypted_name" >/dev/null 2>&1; then
    legacy_encrypted_size="$(stat -c%s "$BACKUP_DIR/$encrypted_name")"
  elif [[ -f "$BACKUP_DIR/$encrypted_name" ]]; then
    legacy_encrypted_size="$(stat -f%z "$BACKUP_DIR/$encrypted_name")"
  else
    legacy_encrypted_size=0
  fi
  if [[ "$legacy_encrypted_size" -le 52 ]]; then
    rm -f -- "$BACKUP_DIR/$encrypted_name"
  fi
  compose exec -T postgres sh -c "rm -f '$legacy_source' '$legacy_encrypted' '$legacy_encrypted.partial'" || printf 'Warning: could not remove temporary legacy-backup data from the Docker volume.\n' >&2
done
unset legacy_backups
unset passphrase
backup_files=("$BACKUP_DIR"/*.aegisbackup)
if [[ ${#backup_files[@]} -gt 0 ]]; then
  index=0
  while IFS= read -r old_backup; do
    index=$((index + 1))
    if [[ "$index" -gt 3 ]]; then
      rm -f -- "$old_backup"
      printf 'Removed backup beyond the three-backup retention limit: %s\n' "$(basename "$old_backup")"
    fi
  done < <(ls -1t "${backup_files[@]}")
fi

printf '[AEGIS_PROGRESS:100] Encrypted database backup completed\n'
printf 'Backup saved to %s\n' "$backup_path"
printf 'The backup password is not stored. Keep it separately; a forgotten password cannot be recovered.\n' >&2
