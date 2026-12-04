#!/usr/bin/env bash
# Takes one encrypted backup of the database now and writes it to the restic repository.
#
# Usage: deploy/backup.sh TAG
#   TAG labels the snapshot, such as "nightly" or "pre-upgrade".
#
# restic runs pg_dump itself. If pg_dump fails, restic saves no snapshot, so a partial dump
# never looks like a good backup.
set -euo pipefail

# shellcheck source=deploy/backup_environment.sh
source "$(dirname "${BASH_SOURCE[0]}")/backup_environment.sh"

tag="${1:?usage: deploy/backup.sh TAG}"

if ! backups_configured; then
    echo "error: backups are not configured. Set RESTIC_REPOSITORY and RESTIC_PASSWORD." >&2
    exit 1
fi

ensure_repository
restic backup --tag "$tag" --stdin-filename "$DUMP_NAME" --stdin-from-command \
    -- pg_dump --format=custom
