# Portable Container Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make AI-SU reproducibly start on another supported computer from the repository or release bundle with one command, persistent data, and verifiable readiness.

**Architecture:** Build one pinned multi-stage application image containing the compiled SPA and FastAPI runtime, orchestrated with app PostgreSQL and DWH in a unified Compose file. GraphDB/QGIS/forecast sync remain explicit profiles, while idempotent bootstrap jobs restore versioned private snapshots and migrations before the app becomes ready.

**Tech Stack:** Docker/BuildKit, Docker Compose v2, Node 22 build stage, Python 3.12 runtime, PostgreSQL 16/17, FastAPI/Uvicorn, PowerShell, Bash

**Spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Global Constraints

- Supported core startup is `docker compose --profile core up --build -d` after configuration.
- No credential, restricted dataset, model weight, GraphDB licence, or private `.env` enters an image layer or Git.
- Named volumes preserve application DB, DWH, GraphDB, artifact store, and tile cache.
- Restore never overwrites a non-empty volume unless the user runs an explicit restore command.
- Windows Docker Desktop and Ubuntu Docker Engine with Compose v2 are supported.
- Core readiness requires application DB, DWH, migrations, artifact directories, API, and SPA; optional services report separate degraded blockers.
- Existing bundle installers and snapshot checksums remain compatible.

## Review Focus

- First run has no private snapshot: initialise empty schemas and clearly report empty/degraded data rather than crash-loop.
- Existing volumes contain an older schema: migrate once, preserve data, and restart idempotently.
- GraphDB licence or QGIS asset is absent under the full profile: fail that optional service clearly without corrupting core volumes.
- Host ports are occupied: wrappers stop before partial startup and report configurable port variables.
- Docker restart occurs with no network: already built images/artifacts restart and the app remains usable with stale/external-source status.

---

### Task 1: Pinned multi-stage application image

**Files:**
- Modify: `Dockerfile`
- Create: `.dockerignore`
- Create: `scripts/container-entrypoint.sh`
- Modify: `requirements-all.txt`
- Test: `tests/test_container_contract.py`

**Interfaces:**
- Consumes: frontend build, backend package, parser runtime dependencies selected for application/forecast reads.
- Produces: image target `ai-su-app` that runs as non-root, serves the built SPA through FastAPI, executes migrations under an explicit entrypoint mode, and exposes port 8000.

- [ ] **Step 1: Write failing static container contract tests** for pinned base image majors, multi-stage SPA build, non-root user, no `.env`/storage/secrets copy, entrypoint modes, and healthcheck path.
- [ ] **Step 2: Run** `python -m pytest -q -p no:cacheprovider tests/test_container_contract.py` and expect current Dockerfile contract failures.
- [ ] **Step 3: Implement the multi-stage Dockerfile and entrypoint** with BuildKit cache mounts, deterministic dependency installs, signal-safe `exec`, and read/write paths limited to mounted volumes.
- [ ] **Step 4: Build the application image and run its unit contract plus `docker run --rm ... python -m compileall`; expect PASS.**
- [ ] **Step 5: Commit** `build(container): add production AI-SU image`.

### Task 2: Unified Compose profiles and health dependencies

**Files:**
- Modify: `docker-compose.yml`
- Modify: `docker-compose.qgis.yml`
- Modify: `AI-For-Energy-parser/docker-compose.dwh.yml`
- Modify: `AI-For-Energy-parser/docker-compose.graphdb.yml`
- Create: `.env.container.example`
- Test: `tests/test_compose_contract.py`

**Interfaces:**
- Consumes: Task 1 image.
- Produces: services `app`, `app-migrate`, `app-postgres`, `dwh-postgres`, `dwh-init`; optional profile services `graphdb`, `qgis-server`, `qgis-nginx`, `forecast-sync`; named volumes and internal networks.

- [ ] **Step 1: Write failing Compose contract tests** for unique services/ports, pinned images, healthchecks, `service_healthy` ordering, restart policy, persistent volumes, no external-volume prerequisite, and optional licence/GIS profiles.
- [ ] **Step 2: Run `docker compose config` and the contract test** and expect failures from the fragmented current files.
- [ ] **Step 3: Consolidate the core graph** while keeping compatibility override files that delegate to the root Compose definitions instead of creating duplicate containers.
- [ ] **Step 4: Run `docker compose --env-file .env.container.example --profile core config` and full-profile config with safe placeholder paths; expect valid resolved configuration.**
- [ ] **Step 5: Commit** `build(compose): unify portable service profiles`.

### Task 3: Idempotent snapshot bootstrap and migrations

**Files:**
- Create: `scripts/container_bootstrap.py`
- Create: `backend/database/deployment_state.py`
- Create: `tests/test_container_bootstrap.py`
- Modify: `scripts/restore_deployment_snapshot.ps1`
- Modify: `scripts/restore_deployment_snapshot.sh`
- Modify: `backend/api.py`

**Interfaces:**
- Consumes: optional snapshot manifest/dumps, existing migration commands, empty or populated volumes.
- Produces: `bootstrap(snapshot_root, *, restore=False) -> BootstrapReport`; deployment state with schema/snapshot versions; `/api/ready` checks for migrations/artifact store and `/api/ready/full` optional subsystem detail.

- [ ] **Step 1: Write failing bootstrap tests** for empty init, checksum-verified restore, second-run no-op, non-empty mismatch refusal, explicit restore, interrupted state recovery, and no-snapshot degraded start.
- [ ] **Step 2: Run the test** and expect missing bootstrap/state service.
- [ ] **Step 3: Implement locks, state records, migrations, and restore orchestration** without deleting volumes or silently replacing data.
- [ ] **Step 4: Run bootstrap tests against disposable test volumes and backend readiness tests; expect PASS and identical state after restart.**
- [ ] **Step 5: Commit** `feat(deploy): bootstrap versioned data safely`.

### Task 4: Cross-platform one-command wrappers

**Files:**
- Create: `scripts/up.ps1`
- Create: `scripts/up.sh`
- Create: `scripts/down.ps1`
- Create: `scripts/down.sh`
- Modify: `scripts/install_windows.ps1`
- Modify: `scripts/install_ubuntu.sh`
- Test: `tests/test_container_wrappers.py`

**Interfaces:**
- Consumes: Tasks 1–3 Compose/bootstrap.
- Produces: `up` wrappers accepting `-Profile core|full`, environment path, snapshot path, build/pull switches; safe `down` wrappers that never pass `--volumes` by default.

- [ ] **Step 1: Write failing wrapper tests** for environment validation, port preflight, Docker/Compose version, optional licence/snapshot detection, quoting paths with spaces, and absence of destructive volume flags.
- [ ] **Step 2: Run wrapper contract tests** and expect missing scripts.
- [ ] **Step 3: Implement PowerShell and Bash wrappers with matching behaviour**; reuse them from existing installers instead of duplicating service startup logic.
- [ ] **Step 4: Run dry-run/preflight tests on PowerShell and shell syntax checks; expect PASS.**
- [ ] **Step 5: Commit** `feat(deploy): add one-command portable startup`.

### Task 5: Clean-host Compose smoke and persistence test

**Files:**
- Create: `scripts/smoke_container_release.ps1`
- Create: `scripts/smoke_container_release.sh`
- Create: `tests/smoke/test_container_release.py`
- Modify: `scripts/validate_release.py`

**Interfaces:**
- Consumes: complete core profile and a disposable Compose project name.
- Produces: smoke report proving build, migrate/bootstrap, `/api/health`, `/api/ready`, SPA, map catalogue, stop/start persistence, and clean shutdown without volume deletion.

- [ ] **Step 1: Write the failing smoke harness assertions** including a seeded sentinel row/artifact that must survive restart.
- [ ] **Step 2: Run static/dry-run smoke validation** and expect missing harness.
- [ ] **Step 3: Implement isolated smoke scripts** using explicit temporary Compose project/volume names, verified paths, bounded waits, and diagnostic log capture on failure.
- [ ] **Step 4: Run the full core smoke on a clean local Docker context; expect all endpoints ready, the sentinel persisted, and only smoke-owned resources removed after explicit cleanup.**
- [ ] **Step 5: Commit** `test(deploy): prove clean-host startup and persistence`.

### Task 6: Operator documentation and release manifest

**Files:**
- Modify: `README.md`
- Create: `docs/container_deployment.md`
- Create: `docs/container_upgrade_and_recovery.md`
- Modify: `scripts/release_inventory.py`
- Modify: `scripts/finalize_hf_dataset_release.py`
- Modify: `scripts/validate_release.py`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces: short first-run instructions, core/full prerequisites, snapshot/licence handling, backup/upgrade/recovery, ports/volumes, health interpretation, and checksum-addressed release manifest.

- [ ] **Step 1: Add failing documentation/release validation** for one canonical command, required env keys, supported hosts, image/source revisions, snapshot version, no secrets, and recovery warnings.
- [ ] **Step 2: Run release validation** and expect missing container documentation/manifest fields.
- [ ] **Step 3: Rewrite the installation entry point** so advanced legacy installers are linked after the one-command container path, not before it.
- [ ] **Step 4: Run release validation, Compose config, image build, core smoke, and documentation link checks; expect PASS.**
- [ ] **Step 5: Commit** `docs(deploy): document portable AI-SU release`.

