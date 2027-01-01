#!/bin/sh
# Saves the database and all files of a running Docker setup. Run it once a day, see the README.
# Usage: infra/backup.sh [folder]. Backups older than 14 days are deleted, so an account that a
# student deleted is gone from them within 30 days.
set -eu
umask 077   # The backup holds private documents. Only its owner may read it.
cd "$(dirname "$0")/.."
root="${1:-backups}"
name="$(date -u +%Y-%m-%dT%H%M%SZ)"
mkdir -p "$root/$name.part"
# The files come second. A file without a record does no harm, a record without its file does.
docker compose exec -T db pg_dump -U postgres --format=custom examready > "$root/$name.part/db.dump"
docker compose exec -T worker python -m app.files_backup save > "$root/$name.part/files.tar"
mv "$root/$name.part" "$root/$name"   # A folder without .part is complete.
find "$root" -mindepth 1 -maxdepth 1 -type d -name '20??-??-??T*Z*' -mtime +13 -exec rm -r {} +
# The admin page warns if this gets old.
docker compose exec -T redis redis-cli set backup:last "$(date +%s)" > /dev/null
echo "$root/$name"
