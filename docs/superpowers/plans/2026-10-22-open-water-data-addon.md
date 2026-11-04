# Open-water data addon implementation plan

> For agentic workers: execute inline with executing-plans and TDD. No commits, worktrees, new implementer agents, or changes to the frozen transfer ZIPs.

**Goal:** A verified data-only ZIP and Russian one-command installation/rollback guide for the existing AI-SU deployment.

**Architecture:** Reuse the existing full-archive copy/numerical-audit gate and safe ZIP verifier. Add a strict period/AOI contract, then stage and validate the transferred copy in the installed image before atomically switching the read-only archive mount. Recreate only the existing app service while preserving its actual configuration.

**Tech stack:** Python stdlib and existing EO modules; installed Docker image for semantic checks; no host rasterio dependency.

**Spec:** `docs/OPEN_WATER_DATA_ADDON_REQUIREMENTS_RU.md`.

## Global constraints

- Three scopes, original AOIs, 2023-10-21 through 2026-10-21, 37 monthly outcomes each; no silent interpolation or validation-status promotion.
- Each ZIP <=24,000,000,000 bytes. Do not resend application/model images or modify existing DB/model/user data.
- Preserve existing app settings and create a recoverable backup. Read-only archive mount. Hashes before activation; semantic validation on the actual staged copy.
- Current two transfer ZIPs remain byte-for-byte unchanged. Do not mark the full analysis achieved from packaging or tests.

## Review focus

- Three complete single-month jobs must not pass as a three-year archive.
- A different but valid polygon or an outdated method must not pass as the agreed AOI.
- ZIP traversal, symlinks, conflicting names and checksum-consistent but numerically invalid data must fail before activation.
- A public deployment or occupied unrelated service must not silently become a local demo; preserve actual app environment/mounts/ports and restart only its service.
- Restart failure must preserve data and restore the previous active archive; first installation must also have a recovery path.

### Task 1: Strict data preparation

Files: create `scripts/open_water_addon.py`, `tests/test_open_water_addon.py`.

Interface: `prepare_archive(source: Path, target: Path, *, registry: dict | None = None) -> dict` returns a manifest summary after checked copy and independent numeric audit. Reuse `_copy_verified_open_water_archive`; additionally enforce exact dates/months, three unique expected scopes, current method and registry-bound AOI checksums before copying. Refuse an existing target.

- [ ] RED tests: reject short period, duplicate scope, wrong geometry/current-method mismatch and existing target before copying; positive real-raster fixture covers all111 outcomes and retains `COMPUTED_UNVALIDATED` and gaps.
- [ ] Implement and verify focused tests, then configured root suite. No commits.

### Task 2: Staging and reversible activation

Files: create `scripts/install_open_water_addon.py`, `tests/test_install_open_water_addon.py`.

Interface: `install_addon(archive: Path, project: Path, *, prepare_only: bool = False) -> dict`. Reuse safe extraction and sidecar validation from the already installed `install-ai-su.py`. Run offline numerical and method checks using the installed app image, not host scientific dependencies. Inspect current app through its actual Compose identity; retain ports, environment and mounts, replacing only the archive source. A successful staged verification precedes any rename/restart. Preserve backup and support explicit rollback.

- [ ] RED tests with real filesystem/ZIPs and external Docker boundary doubles: bad paths/hashes/period/method/audit fail with original untouched; preserve public/local settings; restart only app; successful activation and restart-failure rollback preserve all material data.
- [ ] Implement and verify targeted tests/root suite. Test with the actual extracted urgent bundle before claiming acceptance. No commits.

### Task 3: Final ZIP and Russian guide

Files: create `scripts/build_open_water_addon.py`, `docs/INSTALL_OPEN_WATER_ADDON_RU.md`; extend addon tests.

Interface: `build(source: Path, output: Path) -> dict` consumes Task1 preparation and includes Task2 standalone installer plus guide and full-file manifest. Enforce24GB decimal cap, write ZIP SHA-256, refuse overwrite and remove only newly created incomplete output files on failure.

- [ ] RED tests: enforce cap and no overwrite, project/model images absent, helper/guide present, all archived bytes match manifest, injected transfer corruption fails installer.
- [ ] Build only after real-data gates. Perform Linux prepare/activation/rollback acceptance on an isolated copy; verify all three series and actual report-map selection. Record full-analysis gaps separately. No commits.

## Execution ledger

Plan self-review: all spec bullets map to Tasks1–3. Task2 consumes Task1's verified data/manifest; Task3 packages Task2 without adding scientific claims. Existing safe helper covers transport, not semantic correctness; the installed-image audit remains required. User has repeatedly requested autonomous inline execution; no new approval pause introduced.

Task1: complete. New preparation rejects short periods, missing/duplicate scopes, wrong method/AOI/association/reference seed/grid/month list and existing target; audited copy is published only after all111 outcomes and hashes pass. RED→GREEN source-root symlink regression verified on Linux. Windows10passed/1skip (symlink privilege); Linux11passed. Configured root387passed/2skipped in96.50s. Actual current archive passes period/AOI contract but is rejected as incomplete without creating a target (`docs/OPEN_WATER_ADDON_LIVE_GATE_2026_10_22.json`). These positive raster fixtures are synthetic and not evidence that real processing is complete.

Ruling: skill workspace helper could not create its directory through Git Bash in the sandbox and retried suffixes on permission errors. Stop only that failing helper; keep the ledger in this plan instead of retrying it or changing permissions outside the task. Cost: task helper bookkeeping is manual; tests and actual release gates remain mandatory. No source/worktree or archive worker is removed.

Task2: in progress, 22 October approximately10:40 local. Added standalone stdlib installer using the installed transport helper, outer/inner hashes, strict period/scopes/method preflight, exact running Compose-app identity and read-only mount inspection. Offline semantic checks use the actual installed image with no network. Automatic and explicit rollback preserve old/new directories and existing public settings; project lock refuses concurrent installation. Windows focused12passed/1POSIX skip; Linux combined preparation/installer24passed. Configured root399passed/3skipped/13upstream Rasterio warnings in96.98s. These boundary tests double Docker, so full installed-bundle acceptance is still required.

Task2 Ruling: stop/start the exact existing app container rather than recreate it from a resolved Compose configuration. Exported startup variables may otherwise be lost, changing public/local settings. Rename only its explicitly allowed read-only archive source; retain adjacent backup and verify the new manifest inside the restarted container. Cost if wrong: restart might retain a stale bind mount. Real isolated Linux test proved old→new reads with the same container identity (`docs/OPEN_WATER_ADDON_BIND_RESTART_ACCEPTANCE_2026_10_22.json`); active-manifest verification still fails closed. The disposable test container/volume were removed; no platform service was touched.

Task2 observed POSIX defect: installed ZIP helper creates0600 files and stage was0700, inaccessible to the image's non-root `ai-su` user. Linux regression first failed, then passed after setting only newly extracted public scientific data directories0755/files0644. Existing source/config/backup permissions are untouched. Installed-image negative test also passed: actual three-year registry-bound plans are understood, but missing111 products trigger `ADDON_NUMERICAL_AUDIT_FAILED` (`docs/OPEN_WATER_ADDON_IMAGE_GATE_2026_10_22.json`). No full-data activation or final addon ZIP exists yet.

Task3 implementation milestone (not final delivery acceptance): added strict `build(source, output)` using Task1 preparation, a full-file outer manifest, standalone installer/verifier/Russian guide, ZIP SHA sidecar,24GB cap, exclusive no-overwrite publication and cleanup limited to files created by this invocation. Actual test ZIPs contain all111synthetic raster outcomes, pass safe extraction/hash checks and omit model/application images; appended corruption fails the sidecar check. Three builder regressions first failed for missing implementation, then passed. A Windows long-path copy failure exposed by nested staging was resolved by shortening only new temporary-directory prefixes. Final focused Windows25passed/2platform skips, Linux27passed. Configured root406passed/3skipped/13Rasterio deprecation warnings in126.84s. No production data ZIP built: actual111outcome gate and isolated extracted-bundle activation/rollback still pending.

Ruling: the user's subsequent aisu-local prompt request changes backend code, not satellite data. Keep this delivery data-only as agreed; do not claim its installer upgrades the prompt in an old image. The guide explicitly separates application update from data installation. Cost: the deployment needs a separately verified backend update for the later prompt changes; frozen two-USB ZIPs remain unchanged.
