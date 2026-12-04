#!/usr/bin/env bash
# End-to-end check of backups, the pre-upgrade backup, and the restore procedure in
# docs/backups.md. It builds the real image, runs a separate Compose project, and removes that
# project when it ends. It needs Docker with Docker Compose, and it takes a few minutes.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CHECK_DIR="$REPO_ROOT/tests/backup_restore"
LOG_FILE="$(mktemp)"
ERROR_LOG_FILE="$(mktemp)"
RECORD_NAME="restore-check-contact"

export COMPOSE_PROJECT_NAME="patron-backup-check-$$"
export COMPOSE_FILE="$REPO_ROOT/compose.yaml:$CHECK_DIR/compose.check.yaml"
# Port 0 lets Docker pick free ports, so the check can run beside a development stack.
export PATRON_APP_PORT=0 PATRON_DB_PORT=0
CHECK_RESTIC_PASSWORD="check-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
export CHECK_RESTIC_PASSWORD
# The app image. The code-only upgrade check switches it to an image with a changed file.
FIRST_RELEASE_IMAGE="$COMPOSE_PROJECT_NAME-app:first-release"
NEXT_RELEASE_IMAGE="$COMPOSE_PROJECT_NAME-app:next-release"
export CHECK_APP_IMAGE="$FIRST_RELEASE_IMAGE"

clean_up() {
    docker compose down --volumes --remove-orphans --rmi local >/dev/null 2>&1 || true
    docker image rm "$FIRST_RELEASE_IMAGE" "$NEXT_RELEASE_IMAGE" >/dev/null 2>&1 || true
    rm -f "$LOG_FILE" "$ERROR_LOG_FILE"
}
trap clean_up EXIT

fail() {
    echo "FAIL: $1" >&2
    exit 1
}

pass() {
    echo "PASS: $1"
}

# Runs a command in a one-off app container and prints its standard output. All its output also
# goes to the log files, which the secrets check reads at the end.
in_app() {
    docker compose run --rm --no-deps --quiet-pull app "$@" 2>>"$ERROR_LOG_FILE" \
        | tee -a "$LOG_FILE"
}

# Waits until the app's healthcheck in compose.yaml passes, which means the home page responds.
wait_for_app() {
    docker compose up --detach --wait app >/dev/null || fail "the app did not become healthy"
}

# Counts the snapshots with a tag. Before the first backup there is no repository (restic exit
# code 10), so the count is 0. Any other restic failure fails the check.
snapshot_count() {
    local tag="$1"
    in_app sh -c "restic snapshots --tag $tag --json || { [ \$? = 10 ] && echo []; }" \
        | python3 -c "import json, sys; print(len(json.load(sys.stdin)))"
}

newest_snapshot_id() {
    local tag="$1"
    in_app restic snapshots --tag "$tag" --latest 1 --json \
        | python3 -c "import json, sys; print(json.load(sys.stdin)[-1]['short_id'])"
}

record_exists() {
    in_app python manage.py shell -c \
        "from django.contrib.auth.models import User; \
print(User.objects.filter(username='$RECORD_NAME').exists())" | tail -n 1
}

check_fresh_install() {
    docker compose up --build --detach --wait --quiet-pull db app backup >/dev/null \
        || fail "the stack did not start"
    wait_for_app
    [[ -n "$(docker compose ps --status running --quiet backup)" ]] \
        || fail "the nightly backup service is not running"
    [[ "$(snapshot_count pre-upgrade)" == 1 ]] || fail "the first start took no backup"
    pass "the first start of a release takes a backup"
}

check_nightly_backup() {
    in_app python manage.py shell -c \
        "from django.contrib.auth.models import User; \
User.objects.create(username='$RECORD_NAME')" \
        >/dev/null
    in_app deploy/backup.sh nightly >/dev/null
    [[ "$(snapshot_count nightly)" == 1 ]] || fail "the nightly backup wrote no snapshot"
    pass "the nightly backup writes a snapshot"

    if docker compose run --rm --no-deps -e RESTIC_PASSWORD=wrong-password app \
        restic snapshots >/dev/null 2>&1; then
        fail "the backup repository opened with a wrong password"
    fi
    pass "the backup repository is encrypted"
}

check_pre_upgrade_backup() {
    # Rolling back one app's migrations makes the next start look like an upgrade.
    in_app python manage.py migrate sessions zero >/dev/null
    docker compose restart app >/dev/null
    wait_for_app
    [[ "$(snapshot_count pre-upgrade)" == 2 ]] || fail "the upgrade took no backup"

    local backup_contents tables_in_backup
    # Single quotes on purpose: $DUMP_NAME expands inside the container.
    # shellcheck disable=SC2016
    backup_contents="$(in_app bash -c 'set -euo pipefail; source deploy/backup_environment.sh
        restic dump --tag pre-upgrade latest "$DUMP_NAME" | pg_restore --list')"
    tables_in_backup="$(grep -c 'TABLE public django_session' <<<"$backup_contents" || true)"
    [[ "$tables_in_backup" == 0 ]] || fail "the pre-upgrade backup ran after the migrations"
    pass "an upgrade takes a backup before migrations run"

    docker compose restart app >/dev/null
    wait_for_app
    [[ "$(snapshot_count pre-upgrade)" == 2 ]] \
        || fail "a restart with no pending migrations took a backup"
    pass "a restart with no upgrade takes no backup"
}

# A release that changes code but adds no migration must still take a backup.
check_code_only_upgrade() {
    docker build --quiet --tag "$NEXT_RELEASE_IMAGE" - >/dev/null <<EOF
FROM $FIRST_RELEASE_IMAGE
USER root
RUN echo "# A code change with no migration." >>/app/patron/home_page.py
USER patron
EOF
    export CHECK_APP_IMAGE="$NEXT_RELEASE_IMAGE"
    wait_for_app
    [[ "$(snapshot_count pre-upgrade)" == 3 ]] || fail "a code-only upgrade took no backup"
    pass "an upgrade with no migrations takes a backup"
}

check_restore_refuses_a_database_with_data() {
    if in_app deploy/restore.sh latest >/dev/null; then
        fail "the restore ran over a database that holds data"
    fi
    pass "the restore refuses a database that holds data"
}

# Follows "Restore from a backup" in docs/backups.md, after the server and its database are lost.
check_restore() {
    local snapshot_id
    snapshot_id="$(newest_snapshot_id nightly)"
    docker compose down >/dev/null
    docker volume rm "${COMPOSE_PROJECT_NAME}_db-data" >/dev/null

    docker compose up --detach --wait db backup-storage >/dev/null
    in_app deploy/restore.sh "$snapshot_id" >/dev/null
    docker compose up --detach app >/dev/null
    wait_for_app
    [[ "$(record_exists)" == "True" ]] || fail "the restored database lacks the record"
    pass "the restore procedure produces a working Patron with the backed-up data"
}

check_no_secret_in_logs() {
    docker compose logs --no-color >>"$LOG_FILE" 2>&1
    if grep --quiet --fixed-strings "$CHECK_RESTIC_PASSWORD" "$LOG_FILE" "$ERROR_LOG_FILE"; then
        fail "the backup password appears in the logs"
    fi
    pass "the backup password does not appear in the logs"
}

check_fresh_install
check_nightly_backup
check_pre_upgrade_backup
check_code_only_upgrade
check_restore_refuses_a_database_with_data
check_restore
check_no_secret_in_logs
echo "All backup and restore checks passed."
