#!/bin/sh
set -eu
umask 077

# libpq requires owner-only password-file permissions, including on Windows-mounted configs.
password_file=$(mktemp)
cat "$PGPASSFILE" > "$password_file"
export PGPASSFILE="$password_file"

exec python3 /opt/aegis/backup_postgres.py "$@"
