# PostgreSQL backup and recovery

This guide does not run a backup or restore. Use a maintenance window and a
separate, verified destination. Never restore over the only copy of the
existing database.

## Create and validate a backup

Use PostgreSQL client tools compatible with the database server. With the
Compose database service running, create a custom-format dump from the
container. In PowerShell, `cmd /c` keeps the redirected dump binary-safe:

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
cmd /c "docker compose --env-file .env.compose exec -T db pg_dump -U twiggy_app -d twiggy_genie -Fc > backups/twiggy_genie_2026-12-23.dump"
```

Use the configured database user and database name instead of the sample
values. Confirm the command exit code and that the resulting file has a
non-zero, plausible size. Validate its archive directory with a compatible
host PostgreSQL client, without restoring:

```powershell
pg_restore --list .\backups\twiggy_genie_2026-12-23.dump
```

If the database service's client version cannot read the dump, use a
`pg_restore` client at the same or a newer PostgreSQL major version than the
server. A dump can generally be restored into the same or a newer server major
version; test extension availability and application compatibility before
upgrading server versions.

## Secure storage and retention

Encrypt backups before they leave the host. Store them in access-controlled,
durable off-host storage with separate credentials from the application.
Restrict read access because dumps contain account and order records. Keep an
operational starting policy such as 7 daily, 4 weekly, and 12 monthly encrypted
copies, then adjust it for recovery objectives, storage limits, and applicable
data-retention rules. Keep at least one copy in a separate failure domain.
Monitor backup job success and free disk space. Do not store dumps in the Docker
build context or a public web directory.

## Restore into an isolated database

First provision a new, empty database on a compatible PostgreSQL server. Verify
the destination name and host before running restore. Do not use `--clean` or
`--if-exists` against an existing database unless an approved recovery plan
explicitly authorizes replacement. For a Compose database, a safe recovery
test should use a separate Compose project and fresh named volume, not the
running application's `postgres_data` volume.

Example after connecting `pg_restore` to that isolated empty destination:

```sh
pg_restore --no-owner --no-privileges --dbname="$RECOVERY_DATABASE_URL" ./twiggy_genie.dump
```

Use a protected credential mechanism for `RECOVERY_DATABASE_URL`; do not put a
real password in shell history, shared scripts, or a report. Restore as a role
with the required object privileges, then inspect the restore exit status and
logs. Do not restore this project into an older PostgreSQL major version than
the source without a separately tested compatibility procedure.

## Recovery verification

On the isolated restored database:

1. Run `alembic current` and compare the restored revision with the application
   image's `alembic heads`.
2. Start the matching application version and verify `/health/ready`.
3. Check representative account, catalog, cart, and order data with read-only
   queries and approved test accounts.
4. Exercise authentication and a non-destructive API read. Do not place or
   cancel real orders as a recovery check.
5. Record restore duration, errors, row-check results, and the tested image and
   PostgreSQL versions.

Only after the isolated restore passes should an authorized operator prepare a
cutover plan. Preserve the original database until the recovery is accepted.
