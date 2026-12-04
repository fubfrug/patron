#!/usr/bin/env bash
# Restores the database from a backup snapshot into an empty database.
#
# Usage: deploy/restore.sh SNAPSHOT
#   SNAPSHOT is a snapshot ID from `restic snapshots`, or "latest".
#
# The script refuses a database that already holds Patron data, so it never overwrites data.
# The restore runs in one transaction: if it fails, the database stays empty.
set -euo pipefail

# shellcheck source=deploy/backup_environment.sh
source "$(dirname "${BASH_SOURCE[0]}")/backup_environment.sh"

snapshot="${1:?usage: deploy/restore.sh SNAPSHOT}"

require_backups_configured
initialized="$(database_initialized)"
if [[ "$initialized" == t ]]; then
    echo "error: the database already holds Patron data. Restore only into an empty database." >&2
    exit 1
fi

restic dump "$snapshot" "$DUMP_NAME" \
    | pg_restore --dbname="$PGDATABASE" --no-owner --single-transaction --exit-on-error
echo "Restored snapshot $snapshot."
