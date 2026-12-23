#!/bin/sh
# Fills deploy/alertmanager.yml from the environment and starts
# Alertmanager (it can't read environment variables itself). With
# --check, only checks the filled-in configuration (CI).
set -eu
: "${ALERT_SMTP_SMARTHOST:?set ALERT_SMTP_SMARTHOST (host:port)}"
: "${ALERT_EMAIL_FROM:?set ALERT_EMAIL_FROM}"
: "${ALERT_EMAIL_TO:?set ALERT_EMAIL_TO}"
sed -e "s|\${ALERT_SMTP_SMARTHOST}|$ALERT_SMTP_SMARTHOST|" \
    -e "s|\${ALERT_EMAIL_FROM}|$ALERT_EMAIL_FROM|" \
    -e "s|\${ALERT_EMAIL_TO}|$ALERT_EMAIL_TO|" \
    -e "s|\${SMTP_USERNAME}|${SMTP_USERNAME:-}|" \
    /deploy/alertmanager.yml > /tmp/alertmanager.yml
if [ "${1:-}" = "--check" ]; then
  exec amtool check-config /tmp/alertmanager.yml
fi
exec /bin/alertmanager --config.file=/tmp/alertmanager.yml --storage.path=/alertmanager "$@"
