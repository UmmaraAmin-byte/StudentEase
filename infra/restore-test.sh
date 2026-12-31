#!/bin/sh
# Proves that a backup works: saves, deletes everything, restores, and compares.
# It DELETES THE DATA of the Docker setup in this folder. Meant for the automatic checks.
set -eu
test "${CI:-}" = true || { echo "Only for a throwaway setup. Set CI=true if this is one."; exit 1; }
cd "$(dirname "$0")/.."
count() {
  docker compose exec -T db psql -U postgres -d examready -At -c \
    "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM document_chunks), (SELECT count(*) FROM pg_policies)"
  docker compose exec -T worker python -c \
    "from app.platform import storage as s; import hashlib as h; [print(k, h.sha256(s.open_stream(k).read()).hexdigest()) for k in sorted(s.list_keys(''))]"
}
before=$(count)
echo "$before"
echo "$before" | grep -q / || { echo "There is no file to compare"; exit 1; }
saved=$(infra/backup.sh)
docker compose down --volumes
docker compose up --detach --wait --wait-timeout 180
test "$(count)" != "$before"
infra/restore.sh "$saved"
docker compose up --detach --wait --wait-timeout 180
test "$(count)" = "$before"
echo "The restored data is the same"
