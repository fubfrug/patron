#!/usr/bin/env bash
# Starts the app container. When migrations are pending on a database that already holds data,
# which is what an upgrade looks like, it takes a backup first. Then it applies the migrations
# and starts the web server. A new image therefore needs no manual step.
set -euo pipefail

# shellcheck source=deploy/backup_environment.sh
source "$(dirname "${BASH_SOURCE[0]}")/backup_environment.sh"

back_up_before_upgrade() {
    if python manage.py migrate --check >/dev/null 2>&1; then
        return
    fi
    local initialized
    initialized="$(database_initialized)"
    if [[ "$initialized" != t ]]; then
        return
    fi
    if ! backups_configured; then
        echo "WARNING: backups are not configured, so this upgrade runs without a backup." >&2
        return
    fi
    echo "Migrations are pending. Taking a backup before the upgrade."
    "$(dirname "${BASH_SOURCE[0]}")/backup.sh" pre-upgrade
}

back_up_before_upgrade
python manage.py migrate --noinput
exec gunicorn patron.wsgi --bind 0.0.0.0:8000
