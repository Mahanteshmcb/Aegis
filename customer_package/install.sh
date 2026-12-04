#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$ROOT"
PROJECT="aegis-customer"
ENV_FILE="$ROOT/.env.customer"
TLS_DIR="$ROOT/customer-data/tls"
MEDIA_DIR="$ROOT/customer-data/media"
ADMIN_FILE="$ROOT/customer-data/initial-admin.txt"
umask 077

compose() {
  docker compose \
    --project-name "$PROJECT" \
    --env-file "$ENV_FILE" \
    -f docker-compose.yml \
    -f deploy/compose.local.yml \
    -f deploy/compose.customer.yml \
    "$@"
}

for command in docker openssl; do
  if ! command -v "$command" >/dev/null 2>&1; then
    printf 'Required command not found: %s\n' "$command" >&2
    exit 1
  fi
done
docker compose version >/dev/null
docker info >/dev/null

mkdir -p "$TLS_DIR" "$MEDIA_DIR"
chmod 700 "$ROOT/customer-data" "$TLS_DIR" "$MEDIA_DIR"

if [[ ! -f "$ENV_FILE" ]]; then
  existing_volume="$(docker volume ls --filter "name=${PROJECT}_postgres_data" --format '{{.Name}}')"
  if [[ -n "$existing_volume" ]]; then
    printf 'Refusing to reuse database volume %s without its original credentials.\n' "$existing_volume" >&2
    exit 1
  fi

  read -r -p 'Initial administrator email: ' admin_email
  if [[ ! "$admin_email" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; then
    printf 'Enter a valid email address using standard characters.\n' >&2
    exit 1
  fi

  postgres_password="$(openssl rand -hex 32)"
  migrator_password="$(openssl rand -hex 32)"
  app_password="$(openssl rand -hex 32)"
  jwt_secret="$(openssl rand -hex 32)"
  admin_password="$(openssl rand -hex 32)"

  cat > "$ENV_FILE" <<EOF
POSTGRES_DB=aegis_db
POSTGRES_USER=aegis_bootstrap
POSTGRES_PASSWORD=$postgres_password
AEGIS_MIGRATOR_PASSWORD=$migrator_password
AEGIS_APP_PASSWORD=$app_password
DATABASE_URL=postgresql+psycopg2://aegis_app:$app_password@postgres:5432/aegis_db
MIGRATION_DATABASE_URL=postgresql+psycopg2://aegis_migrator:$migrator_password@postgres:5432/aegis_db
JWT_SECRET_KEY=$jwt_secret
CORS_ORIGINS=["https://aegis.localhost"]
AEGIS_ALLOWED_HOSTS=["aegis.localhost","127.0.0.1"]
NEXT_PUBLIC_API_URL=https://aegis.localhost
AEGIS_LOCAL_TLS_DIR=./customer-data/tls
AEGIS_PILOT_MEDIA_DIR=./customer-data/media
AEGIS_BOOTSTRAP_ADMIN_EMAIL=$admin_email
AEGIS_BOOTSTRAP_ADMIN_PASSWORD=$admin_password
EOF
  chmod 600 "$ENV_FILE"
  {
    printf 'Administrator: %s\n' "$admin_email"
    printf 'One-time password: %s\n' "$admin_password"
    printf 'Change this password after the first sign-in, then delete this file.\n'
  } > "$ADMIN_FILE"
  chmod 600 "$ADMIN_FILE"
fi

if [[ ! -f "$TLS_DIR/pilot.crt" && ! -f "$TLS_DIR/pilot.key" ]]; then
  docker run --rm \
    --mount "type=bind,source=$TLS_DIR,target=/tls" \
    --entrypoint sh alpine:3.23 -c \
    "set -eu; trap 'rm -f /tls/ca.key /tls/pilot.csr /tls/ca.srl' EXIT; apk add --no-cache openssl >/dev/null; openssl req -x509 -newkey rsa:3072 -nodes -days 3650 -keyout /tls/ca.key -out /tls/ca.crt -subj /CN=Aegis-Local-Localhost-CA -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign; openssl req -new -newkey rsa:3072 -nodes -keyout /tls/pilot.key -out /tls/pilot.csr -subj /CN=aegis.localhost -addext subjectAltName=DNS:aegis.localhost; openssl x509 -req -in /tls/pilot.csr -CA /tls/ca.crt -CAkey /tls/ca.key -CAcreateserial -out /tls/pilot.crt -days 365 -sha256 -copy_extensions copy"
  chmod 600 "$TLS_DIR/pilot.key"
elif [[ ! -f "$TLS_DIR/pilot.crt" || ! -f "$TLS_DIR/pilot.key" ]]; then
  printf 'TLS directory must contain both pilot.crt and pilot.key; refusing partial replacement.\n' >&2
  exit 1
fi

compose config --quiet
compose up --detach --build --wait --wait-timeout 300

if grep -q '^AEGIS_BOOTSTRAP_ADMIN_EMAIL=.' "$ENV_FILE"; then
  temporary_env="$ENV_FILE.tmp"
  while IFS= read -r line || [[ -n "$line" ]]; do
    case "$line" in
      AEGIS_BOOTSTRAP_ADMIN_EMAIL=*|AEGIS_BOOTSTRAP_ADMIN_PASSWORD=*)
        line="${line%%=*}="
        ;;
    esac
    printf '%s\n' "$line" >> "$temporary_env"
  done < "$ENV_FILE"
  mv -f "$temporary_env" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  compose up --detach --force-recreate --wait --wait-timeout 180 backend
fi

printf 'Aegis is running at https://aegis.localhost\n'
if [[ -f "$ADMIN_FILE" ]]; then
  printf 'Initial login details: %s\n' "$ADMIN_FILE"
fi
