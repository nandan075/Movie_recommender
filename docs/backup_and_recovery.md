# Backup and recovery

Keep the frozen model and its release inputs in private local storage. Archive the approved Git commit, Compose file versions, previous image IDs and the model manifest SHA-256 alongside the operating notes. Store private env and TLS material with the owner's restricted credentials, apart from repository artifacts. Keep one offline encrypted copy where capacity permits.

## Catalogue-only demo seed

```bash
bash scripts/demo_backup.sh export-catalogue SOURCE_PG_CONTAINER /private/catalogue-archive
bash scripts/demo.sh "$envfile" prepare-db
bash scripts/demo_backup.sh restore-catalogue cinematch-phase4-db-1 /private/catalogue-archive
```

The source is a running, authorized PostgreSQL container with `POSTGRES_USER` and `POSTGRES_DB`. The data-only custom-format archive includes `CatalogSnapshot`, `Genre`, `Movie`, `ExternalMovieId` and `MovieGenre`. Run migration deploy before data restore. The destination must have empty catalogue and user tables. A successful restore sets the movie and genre sequences, analyzes tables and leaves the schema and indexes maintained by Prisma. The measured export is 210,451,975 bytes. Restore on a clean demo volume verified all 1,538,596 available movies, both fingerprints, five migrations and zero user, session, rating, review and interaction rows.

## Full backup and isolated restore

```bash
bash scripts/demo_backup.sh backup cinematch-phase4-db-1 /private/full-backup-new
# Start only PostgreSQL in a separate cinematch-phase4-recovery project
# with its own env file, unpublished port and a fresh volume.
bash scripts/demo_backup.sh restore cinematch-phase4-recovery-db-1 /private/full-backup-new
```

The full demo archive was verified at 210,517,022 bytes with SHA-256 `34fc6e0e8a321b1395bfa4bc204fdebd3562ec1719e1d9bfe9d0a7a2084db1b3`. The restore rejected a damaged copy, then restored the valid archive into a separate unmigrated volume in roughly 58 seconds including verification and shutdown. Checks found 1,538,596 available movies, both fingerprints, all five migrations, five synthetic demo-account records and zero invalid indexes.

Use a previously nonexistent, private output directory for each archive. Each successful backup contains a custom PostgreSQL dump, SHA-256 digest and completion marker. Validate the checksum before restore and retain archive provenance. The full restore requires an unmigrated destination and uses one database transaction. Validate permissions, constraints, migrations, fingerprints, rows and application behavior before switching an application to the restored database. Do not restore development accounts into a demo exposed to other viewers.

Redis persists the BullMQ state in the existing `redis-data` volume using AOF with `noeviction`. During a recovery preserve that volume. For a consistent offline AOF copy, stop job producers and Redis before copying the entire AOF directory and record Redis version and volume identity. Treat caches as regenerable after restore. Audit pending and failed job state before resuming workers. The PostgreSQL archive and Redis volume have separate consistency boundaries.

## Application rollback

The local rollback switched to the previous Phase 3 frontend Docker image, checked an SPA deep link and API readiness over trusted HTTPS, then switched back to the accepted Phase 4 image and checked the same paths. The underlying service volumes were preserved.

Record image IDs before deploying. Restart the affected app container using the prior image and the same private configuration only after verifying schema compatibility. Confirm same-origin HTTPS, SPA routes and API readiness before declaring recovery. Keep the failed image tag and previous production volumes for diagnosis. If data restoration is needed, restore into a fresh volume and switch after verifying it. Preserve the old database until the owner approves retention or retirement. [Runbook](production_runbook.md)
