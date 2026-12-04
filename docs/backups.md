# Backups and upgrades

> **Critical invariant:** a backup is only as safe as its password. If you lose
> `RESTIC_PASSWORD`, nobody can read the backups, including you. Keep a copy of it away from
> the server, such as in your organization's password manager.

Patron backs up its database every night, encrypted, to storage that you choose. It also takes a
backup before each upgrade, before any migration runs. This page is for the Admin who runs the
server.

## What you get

| Backup | When it runs | restic tag |
|---|---|---|
| Nightly | Every day at 08:00 UTC, from the `backup` service | `nightly` |
| Pre-upgrade | When the app container starts a release for the first time, or has migrations to apply | `pre-upgrade` |

Each backup is one `pg_dump` of the database, stored as a snapshot in a
[restic](https://restic.readthedocs.io/) repository. restic encrypts the snapshot on the server
before it uploads it, so the storage provider never sees your data. If `pg_dump` fails, restic
saves no snapshot, so a failed dump never looks like a good backup.

The app container knows a release by a fingerprint of its files: code, scripts, and locked
dependencies. Any upgrade changes the fingerprint, even one with no migrations. Each
pre-upgrade snapshot also carries the tag `release-FINGERPRINT`. A restart of the same release
finds that snapshot and takes no new backup. The first start of a fresh install takes a backup
of the empty database.

## Set up backups

You need off-site storage that restic supports, such as an S3-compatible bucket, Backblaze B2,
or an SFTP server. See restic's
[list of storage backends](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html).

1. Create a bucket, or a folder on the storage, for Patron's backups.
2. Create storage credentials that can read and write only that bucket.
3. Generate a long random password for the repository, for example with `openssl rand -hex 32`.
4. Save the password in your password manager.
5. Create a file named `backup.env` next to `compose.yaml`, with the settings for your storage.
6. Run `chmod 600 backup.env`, so only you can read the file.
7. Run `docker compose up -d`.

An example `backup.env` for an S3-compatible bucket:

```bash
RESTIC_REPOSITORY=s3:https://s3.us-east-1.amazonaws.com/your-patron-backups
RESTIC_PASSWORD=your-long-random-password
AWS_ACCESS_KEY_ID=your-access-key-id
AWS_SECRET_ACCESS_KEY=your-secret-access-key
```

The file uses restic's own environment variables. Each storage backend names its credential
variables on the backend's page in the restic documentation.

Git ignores `backup.env`, and the Docker build leaves it out of the image. No backup secret goes
in `compose.yaml`. The first backup creates the restic repository.

If `backup.env` does not exist, Patron starts without backups. Each night the `backup` service
logs `backups are not configured`, and each upgrade logs a warning.

### Check that backups work

1. Run `docker compose run --rm --no-deps app deploy/backup.sh nightly`.
2. Run `docker compose run --rm --no-deps app restic snapshots`.

The output of step 2 lists the snapshot from step 1.

## Restore from a backup

Use these steps after you lose the server or its database. The restore script writes only into
an empty database. It refuses a database that holds Patron data, so it never overwrites data.

1. On the new server, run `git clone https://github.com/fubfrug/patron.git`.
2. In the `patron` folder, run `git checkout VERSION`. Use the version that made the backup, or
   a newer one.
3. Put your `backup.env` next to `compose.yaml`. Get the password from your password manager.
4. Run `docker compose build`.
5. Run `docker compose up -d --wait db`.
6. Run `docker compose run --rm --no-deps app restic snapshots`.
7. Pick the snapshot to restore, and note its ID.
8. Run `docker compose run --rm --no-deps app deploy/restore.sh SNAPSHOT_ID`, with the ID
   from step 7.
9. Run `docker compose up -d`.
10. Open Patron and confirm that your records are there.

The output of step 8 ends with `Restored snapshot SNAPSHOT_ID.` If the restore fails, the
database stays empty, and you can run step 8 again.

To restore over a database that still holds data, first remove the data.

Warning: the next command deletes the database. Confirm that the snapshot you want exists
before you run it.

```bash
docker compose down --volumes
```

Then follow the steps above from step 5.

[`tests/backup_restore/check_backup_restore.sh`](../tests/backup_restore/check_backup_restore.sh)
runs steps 5 to 10 in CI against a real backup, on every pull request.

## Upgrade Patron

1. Get the new version of Patron.
2. Run `docker compose up -d --build`.

When the app container starts a new release, it takes a `pre-upgrade` backup first. Then it
applies any migrations. If the backup fails, the container stops before the new release serves
a request or runs a migration. Check the logs with `docker compose logs app`.

## What backups do not do

- **Remove old snapshots.** Snapshots build up over time. To remove old ones, run
  [`restic forget --prune`](https://restic.readthedocs.io/en/stable/060_forget.html) with the
  retention policy you want.
- **Watch for failures.** A failed nightly backup logs an `ERROR` line in
  `docker compose logs backup`. Check the logs, or run `restic snapshots`, from time to time.
