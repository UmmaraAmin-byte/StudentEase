#!/bin/sh
# Runs ExamReady on a public server with HTTPS and daily backups. Works on Ubuntu and Debian,
# on Intel, AMD and Arm processors. The server needs 8 GB of memory and 30 GB of disk.
#
#   infra/server.sh install    the first time. Asks for the domain, the name and the contact.
#   infra/server.sh update     backs up, gets the newest version and starts it
set -eu
cd "$(dirname "$0")/.."
compose="docker compose -f docker-compose.yml -f docker-compose.server.yml"

ask() {   # ask NAME QUESTION: stores the answer in .env, unless there is one already
  grep -q "^$1=." .env && return
  printf '%s: ' "$2"
  read -r answer
  # Quotes would end the value early, and a dollar sign would be replaced by Docker.
  case $answer in '' | *[\'\$\\]*) echo "Please enter a text without ' \$ or \\" >&2; exit 1 ;; esac
  store "$1" "'$answer'"
}

store() {
  grep -v "^$1=" .env > .env.new || true
  printf '%s=%s\n' "$1" "$2" >> .env.new
  mv .env.new .env
  chmod 600 .env
}

start() {
  $compose up --build --detach --wait --wait-timeout 600
  docker image prune --force > /dev/null
}

case ${1:-} in
  install)
    docker compose version > /dev/null 2>&1 || { echo "Install Docker first: https://docs.docker.com/engine/install/" >&2; exit 1; }
    umask 077
    [ -f .env ] || cp .env.example .env
    for name in POSTGRES_PASSWORD APP_DB_PASSWORD JWT_SECRET S3_SECRET_KEY; do
      grep -q "^$name=." .env || store "$name" "$(openssl rand -hex 32)"
    done
    ask DOMAIN "Domain, such as examready.pk"
    ask OPERATOR_NAME "Your name or company, for the terms and the privacy notice"
    ask OPERATOR_CONTACT "Contact email that students see"
    domain=$(sed -n "s/^DOMAIN='\{0,1\}\([^']*\)'\{0,1\}$/\1/p" .env)
    store PUBLIC_URL "https://$domain"
    store COOKIE_SECURE true
    start
    # Every night at 2:00. A second install does not add a second line.
    line="0 2 * * * $(pwd)/infra/backup.sh > $(pwd)/backup.log 2>&1"
    (crontab -l 2> /dev/null | grep -vF "$(pwd)/infra/backup.sh" || true; echo "$line") | crontab -
    infra/backup.sh
    echo "ExamReady runs at https://$domain"
    echo "Create your account there, then run: $compose exec api python -m app.admin make-admin EMAIL"
    ;;
  update)
    infra/backup.sh
    git pull --ff-only
    start
    ;;
  *)
    sed -n '2,7s/^# \{0,1\}//p' "$0"
    exit 1
    ;;
esac
