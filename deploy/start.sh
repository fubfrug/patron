#!/usr/bin/env bash
# Starts the app container. Every start takes a backup first, because any start may run a new
# release, and the container cannot reliably tell an upgrade from a restart. Then it applies any
# pending migrations, brings installed plugins' preset Roles up to date, and starts the web
# server. A new image therefore needs no manual step.
set -euo pipefail

# shellcheck source=deploy/backup_environment.sh
source "$(dirname "${BASH_SOURCE[0]}")/backup_environment.sh"

if backups_configured; then
    echo "Taking a backup before Patron starts."
    "$DEPLOY_DIR/backup.sh" pre-start
else
    echo "WARNING: backups are not configured, so Patron starts without a backup." >&2
fi

if ! python manage.py migrate --check >/dev/null 2>&1; then
    python manage.py migrate --noinput
fi
python manage.py sync_plugins
exec gunicorn patron.wsgi --bind 0.0.0.0:8000
