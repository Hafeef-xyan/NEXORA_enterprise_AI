#!/bin/sh
# Docker secrets as environment variables, for programs that read their
# settings only from the environment. compose.prod.yaml runs it before
# each image's own entrypoint: `sh /deploy/with-secrets.sh <command...>`.
#
# 1. Each file in /run/secrets becomes a variable of the same name.
# 2. "{{NAME}}" inside any variable is replaced by that secret, so a
#    connection URL never holds a password in a compose or env file.
#    Secrets used this way must be URL-safe: deploy/make_secrets.py makes
#    them from hex digits.
set -eu

for file in /run/secrets/*; do
  [ -f "$file" ] || continue
  name=$(basename "$file")
  value=$(cat "$file")
  export "$name=$value"
done

for var in $(env | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*{{[A-Za-z_][A-Za-z0-9_]*}}.*/\1/p'); do
  eval "current=\${$var}"
  for file in /run/secrets/*; do
    [ -f "$file" ] || continue
    name=$(basename "$file")
    case "$current" in
      *"{{$name}}"*)
        current=$(printf '%s' "$current" | sed "s|{{$name}}|$(cat "$file")|g")
        ;;
    esac
  done
  case "$current" in
    *"{{"*"}}"*)
      echo "with-secrets: $var names a secret this service doesn't have" >&2
      exit 1
      ;;
  esac
  export "$var=$current"
done

exec "$@"
