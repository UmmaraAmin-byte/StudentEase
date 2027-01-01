#!/bin/sh
# Replaces the database with a backup and puts its files back. Everything newer is lost.
# Usage: infra/restore.sh backups/2027-01-31T020000Z
set -eu
cd "$(dirname "$0")/.."
test -s "$1/db.dump" && test -s "$1/files.tar"
docker compose stop api worker reader
docker compose exec -T db pg_restore -U postgres --exit-on-error --clean --if-exists \
  --single-transaction -d examready < "$1/db.dump"
docker compose run --rm -T --no-deps worker python -m app.files_backup load < "$1/files.tar"
docker compose start api worker reader
