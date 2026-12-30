#!/bin/sh
# Copy NEXORA's backups from this server to an S3 bucket, so they survive
# losing the server. Run once a day by cron: see "Copy backups to S3" in
# deploy/README.md.
#
#   backup-to-s3.sh <bucket> [backup folder]
#
# Never deletes anything in the bucket; let a lifecycle rule there do it.
# Fails when the newest backup is over 26 hours old, so a backup job that
# stopped can't go unnoticed behind a copy that still "works".
set -eu
PATH="$PATH:/usr/local/bin:/snap/bin"

bucket=${1:?"usage: backup-to-s3.sh <bucket> [backup folder]"}
folder=${2:-/srv/nexora/backups}

# The manifest is written last, so one means a complete backup.
if [ -z "$(find "$folder" -maxdepth 1 -name 'nexora-*.json' -mmin -1560)" ]; then
    echo "No complete backup from the last 26 hours in $folder" >&2
    exit 1
fi

# Names starting with a dot are backups still being written.
aws s3 sync "$folder" "s3://$bucket/backups/" --exclude '.*' --only-show-errors
echo "Backups in $folder are copied to s3://$bucket/backups/"
