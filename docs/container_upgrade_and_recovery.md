# AI-SU container upgrade and recovery

## Before every upgrade

1. Take a PostgreSQL custom-format backup of both databases and export GraphDB N-Quads.
2. Copy the artifact/model volumes or snapshot them with the storage platform.
3. Save `.env`, the GraphDB licence, the current source revision and `bundle-manifest.json` in private storage.
4. Run `python scripts/validate_release.py` and verify snapshot SHA-256 checksums.

Do not use `docker compose down --volumes` during an ordinary upgrade. That flag deletes named data volumes. The supplied `down.ps1` and `down.sh` deliberately omit it.

## Upgrade

Fetch or unpack the new source revision, retain the private `.env` and snapshot paths, then run `up.ps1`/`up.sh` again. Migration and bootstrap jobs are idempotent: current state is a no-op, older schemas receive additive migrations, and filled stores are preserved.

After startup verify:

```text
GET /api/health
GET /api/ready
GET /api/ready/full
GET /api/gis/qgis/basins
```

The basin endpoint must contain the eight stable IDs. Run `scripts/smoke_container_release.*` on a disposable host/project to prove restart persistence.

## Snapshot restore

Automatic restore is allowed only into an empty store. If the store is populated and the snapshot identity differs, bootstrap refuses and instructs the operator to use explicit `--restore`. Before doing so, make a backup and confirm that the snapshot manifest is `VERIFIED` and all hashes match.

Legacy restore scripts replace DWH contents and GraphDB statements and display a destructive warning. Never point them at an unverified directory.

## Recovery

- If startup stops before app creation, inspect `docker compose ps` and the logs for `app-migrate` and `dwh-init`; fix configuration and rerun the same up command.
- If deployment state says `initializing` after an interrupted one-shot container, bootstrap safely resumes. A live concurrent bootstrap lock is not bypassed.
- If core is ready but `/api/ready/full` is degraded, repair GraphDB licence/repository or QGIS assets without deleting core volumes.
- If an upgrade fails after migration, stop services without deleting volumes, restore the pre-upgrade backup/snapshot explicitly, then start the matching source/image revision.
- If external forecast/EO/model services are offline, retain cached artifacts and treat their freshness as stale/degraded; do not convert missing data to zero.

The isolated smoke harness deletes volumes only when explicitly run with cleanup and only for a project name beginning `ai-su-smoke-`.
