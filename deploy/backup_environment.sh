#!/usr/bin/env bash
# Shared setup for the backup and restore scripts. Source this file; do not run it.
#
# restic reads its repository, password, and storage credentials from its own environment
# variables, such as RESTIC_REPOSITORY, RESTIC_PASSWORD, and AWS_SECRET_ACCESS_KEY.
# pg_dump, pg_restore, and psql read the PG* variables set below.

# The database name and user match DATABASES in patron/settings.py.
export PGHOST="${PATRON_DB_HOST:-localhost}"
export PGPORT="${PATRON_DB_PORT:-5432}"
export PGDATABASE=patron
export PGUSER=patron
export PGPASSWORD="${PATRON_DB_PASSWORD:?PATRON_DB_PASSWORD is not set}"

# The name of the database dump inside each restic snapshot.
export DUMP_NAME=patron.dump

# restic exits with this code when the repository does not exist yet (restic 0.17 and later).
readonly RESTIC_NO_REPOSITORY=10

backups_configured() {
    [[ -n "${RESTIC_REPOSITORY:-}" ]]
}

# Creates the restic repository on first use. Any other failure to open it is an error.
ensure_repository() {
    local status=0
    restic cat config >/dev/null 2>&1 || status=$?
    if [[ "$status" == "$RESTIC_NO_REPOSITORY" ]]; then
        restic init
        return
    fi
    if [[ "$status" != 0 ]]; then
        echo "error: cannot open the backup repository. Check RESTIC_REPOSITORY," \
            "RESTIC_PASSWORD, and the storage credentials." >&2
        return 1
    fi
}

# Prints "t" once migrations have run, which means the database holds Patron data worth
# keeping, and "f" for an empty database. Assign the output to a variable, so that `set -e`
# stops the script if psql fails.
database_initialized() {
    psql --no-psqlrc --tuples-only --no-align \
        --command "SELECT to_regclass('public.django_migrations') IS NOT NULL"
}
