#!/usr/bin/env bash
# Runs deploy/backup.sh once a night, for the backup service in compose.yaml.
# A failed backup is logged, and the next night's backup still runs.
set -euo pipefail

# shellcheck source=deploy/backup_environment.sh
source "$(dirname "${BASH_SOURCE[0]}")/backup_environment.sh"

# 08:00 UTC is 2 or 3 a.m. in US Central time, when nobody is likely to be at work.
readonly BACKUP_TIME_UTC="08:00"

seconds_until_next_backup() {
    local now next
    now="$(date --utc +%s)"
    next="$(date --utc --date "today $BACKUP_TIME_UTC" +%s)"
    if ((next <= now)); then
        next="$(date --utc --date "tomorrow $BACKUP_TIME_UTC" +%s)"
    fi
    echo "$((next - now))"
}

while true; do
    sleep "$(seconds_until_next_backup)"
    if ! "$DEPLOY_DIR/backup.sh" nightly; then
        echo "ERROR: the nightly backup failed. The next one runs at $BACKUP_TIME_UTC UTC." >&2
    fi
done
