#!/bin/sh
# Sign-in accounts for a demo on a managed database: gives the first ERP
# user of each role the password in LOGIN_PASSWORD, and prints their
# usernames. Everyone who knows it can sign in as any of them, so use it
# with sample data only. Running it again resets those passwords.
set -eu

: "${LOGIN_PASSWORD:?set LOGIN_PASSWORD}"
export PGHOST="$DB_HOST" PGPORT="$DB_PORT" PGDATABASE="$DB_NAME" PGUSER="$DB_USER" PGPASSWORD="$DATABASE_PASSWORD"

users=$(psql -tA -v ON_ERROR_STOP=1 -c "select distinct on (lower(role)) username from users
  where lower(role) in ('admin','sales','fin','ops','buyer','cs','hr')
  and id not in (select user_id from app_employee_departures) order by lower(role), id")
for username in $users; do
  printf '%s\n' "$LOGIN_PASSWORD" | python -m app.cli.manage_users set-password "$username" --password-stdin
done
