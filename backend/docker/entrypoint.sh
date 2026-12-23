#!/bin/sh
# Runs before every command in the backend image (API and setup job).
#
# Without JWT_SECRET_KEY in the environment or as a Docker secret, the
# stack keeps its own random secret on the state volume: made on first
# start, reused after, so sign-ins survive restarts. Set JWT_SECRET_KEY
# to manage it yourself.
set -eu

if [ -z "${JWT_SECRET_KEY:-}" ] && [ ! -s /run/secrets/JWT_SECRET_KEY ]; then
  secret_file="$NEXORA_STATE_DIR/jwt_secret"
  if [ ! -s "$secret_file" ]; then
    umask 077
    python -c "import secrets; print(secrets.token_urlsafe(48))" > "$secret_file.tmp"
    mv "$secret_file.tmp" "$secret_file"
  fi
  JWT_SECRET_KEY=$(cat "$secret_file")
  export JWT_SECRET_KEY
fi

exec "$@"
