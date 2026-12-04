#!/usr/bin/env bash
# Starts the app container. Before a new release first runs, or before migrations run, it takes
# a backup. Then it applies any pending migrations and starts the web server. A new image
# therefore needs no manual step.
set -euo pipefail

# shellcheck source=deploy/backup_environment.sh
source "$(dirname "${BASH_SOURCE[0]}")/backup_environment.sh"

# Prints a fingerprint of the app's files: its code, its scripts, and its locked dependencies.
# Any upgrade changes it, including one with no migrations.
release_fingerprint() {
    (
        cd "$DEPLOY_DIR/.."
        find . -type f -not -path '*/__pycache__/*' -print0 \
            | sort --zero-terminated \
            | xargs --null sha256sum \
            | sha256sum \
            | cut --characters=1-16
    )
}

# True if the repository already holds a backup taken before this release first started.
# If restic fails, the answer is false, so the backup runs and reports the failure.
release_backed_up() {
    local release="$1" snapshots
    snapshots="$(restic snapshots --tag "release-$release" --json)" || return 1
    [[ "$snapshots" != "[]" ]]
}

back_up_before_upgrade() {
    local migrations_pending="$1" release
    if ! backups_configured; then
        echo "WARNING: backups are not configured, so Patron starts without a backup." >&2
        return
    fi
    ensure_repository
    release="$(release_fingerprint)"
    if [[ "$migrations_pending" == false ]] && release_backed_up "$release"; then
        return
    fi
    echo "Taking a backup before release $release starts."
    "$DEPLOY_DIR/backup.sh" "pre-upgrade,release-$release"
}

migrations_pending=false
python manage.py migrate --check >/dev/null 2>&1 || migrations_pending=true

back_up_before_upgrade "$migrations_pending"
if [[ "$migrations_pending" == true ]]; then
    python manage.py migrate --noinput
fi
exec gunicorn patron.wsgi --bind 0.0.0.0:8000
