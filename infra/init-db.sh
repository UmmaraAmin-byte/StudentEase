#!/bin/sh
# Creates the app's own database role. It is not a superuser, because PostgreSQL
# skips row-level security for superusers.
set -eu
psql -v ON_ERROR_STOP=1 -v password="$APP_DB_PASSWORD" --username postgres <<'SQL'
CREATE ROLE examready LOGIN NOSUPERUSER PASSWORD :'password';
CREATE DATABASE examready OWNER examready;
CREATE DATABASE examready_test OWNER examready;
SQL
