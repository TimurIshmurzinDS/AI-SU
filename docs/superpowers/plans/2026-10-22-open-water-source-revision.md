# Open-water source revision implementation plan

> **For agentic workers:** Execute inline with executing-plans and TDD. User explicitly requested autonomous completion; no new approval pause, worktrees, commits, duplicated implementation agents, or changes to frozen ZIPs.

**Goal:** Create an auditable new source-corrected dataset revision, reusing unchanged products and resetting only months with genuinely changed numerical inputs.

**Architecture:** Consume the completed read-only full-period census and closed source-calibration registry. Lock stopped source jobs, copy into a new owned staging root, compare exact normalized numerical inputs, preserve unchanged source order/checksums, and publish a revision receipt only after copied-product auditing. Original source remains untouched.

**Tech stack:** Python, existing archive/census/radiometry validators, rasterio/shapely numeric audit; no new dependencies.

**Spec:** `docs/OPEN_WATER_SOURCE_REVISION_REQUIREMENTS_RU.md`.

## Global constraints

- Original three AOIs,2023-10-21—2026-10-21,37months each,30m/EPSG:6933,current method/association remain unchanged.
- Source jobs stopped and exclusively locked before copying. No existing target overwrite or links.
- No source-index reuse under changed ordered numerical inputs. No scientific-status promotion or gap interpolation.
- No code changes to active/frozen application images as a side effect; new data is not activated or shipped by this preparation command.

## Review focus

- Equivalent scene IDs with different cloud rank or calibration must reset the affected copied month.
- Different irrelevant STAC wrapper metadata must not silently replace old source provenance or reorder a reused raster.
- Invalid/missing footprints or in-AOI source calibration cannot be waived as bbox-only; only a proved disjoint valid footprint can be excluded.
- A live source writer, incomplete source registry, conflicting existing target or failed copied audit must leave the source and target untouched.
- A zero-valid/ice-limited month cannot become COMPLETE merely because an irrelevant rejection disappeared.

### Task1: Offline catalogues and reuse decisions

Files: create `scripts/revise_open_water_sources.py`, `tests/test_revise_open_water_sources.py`.

Interfaces: `numerical_inputs_equal(old: list[dict], new: list[dict]) -> bool`; `revised_catalogues(plan: dict, census: dict, registry_root: Path) -> dict[str, dict]`. Strictly validate exact request/AOI and normalized calibration; no remote HTTP in these functions. Partition by each original monthly request window. Preserve explicit relevant rejections rather than inferring completeness from100%pixels.

- [x] RED tests: same IDs/different cloud or calibration are unequal; wrapper-only differences preserve numerical equality; proofless in-AOI ambiguity rejects; valid disjoint raw footprint excluded; invalid footprint never silently excluded; partial census rejected.
- [x] Implement and run focused tests plus configured root suite. Expected: all named checks pass, no production archive mutations.

### Task2: Atomic copied revision and receipts

Interface: `prepare_revision(source: Path, target: Path, census_root: Path, registry_root: Path) -> dict`. Validate original archive contract, census and registry manifests/record hashes; lock all source jobs and reject active RUNNING jobs. Copy source to owned staging root, install the closed registry as the new default while retaining old registry history. For equivalent catalogues preserve old scene objects/order and TIFF bytes; recompute metadata-quality state from validated tile summaries. For changed numerical inputs remove only that new staging month's products/checkpoints, retain the verified new catalogue, and list it for recomputation. Reset copied job publication/status, retain original plan identity, audit all reused published months, emit receipt with old/new hashes, then publish the absent target.

- [x] RED tests with111small real-raster fixture outcomes: stopped source preserved; changed single month reset with all other masks byte-identical; bbox-only metadata correction keeps raster/source index; ice-limited outcome stays limited; running writer/existing target/incomplete registry/copied integrity failure refuse safely.
- [ ] Implement, focused Windows/Linux tests and configured root suite. Expected: passing unit/integration gates; no claim that synthetic fixtures validate actual measurements.
- [ ] Once actual census and calibration close, request graceful stops, verify all source workers terminal, prepare the real new revision, audit it, and resume only its remaining/reset work. Inspect actual target before changing any application mount or building final addon. Expected: receipt matches all three scopes; exact original scientific parameters retained; no source archive overwritten.

## Execution ledger

Spec self-review: Task1 owns source completeness and numerical-input equivalence; Task2 owns stopped-source locking, copy/receipts, quality recovery and unchanged-byte audit. No unimplemented interface crosses into the existing final addon builder: it still consumes the same three job plans/monthly results and requires111outcomes. Source-index ordering and ice-limited preservation have explicit tests.

Ruling: dataset-root revision keeps job IDs for unchanged scientific parameter plans and records dataset identity separately. This follows existing job IDs being parameter hashes, not output-content hashes; every monthly result and mask remains checksum-bound. Cost if wrong: consumers that cache by job ID alone may see stale metadata; application activation/refresh must be tested and saved reports remain immutable snapshots. Do not present old report acceptance as acceptance of the new dataset.

Task1 complete:14 focused revision tests, combined OpenArchive39 tests passed Windows and Linux; configured root420passed/3skipped/13Rasterio deprecation warnings. Full discovery closed;392 exact-AOI radiometric source checks verified,0failed/0pending. Read-only real dry-run identifies one computed river month needing new pixels (2026-05) and lake2026-05 metadata-only recovery; no archive mutation.

Task2 implementation: eight new RED tests failed for missing prepare_revision; after implementation22 focused revision tests passed Windows and Linux (Linux56 upstream Shapely deprecation warnings). Tests use111 tiny genuine raster outcomes with synthetic pixels; they are not scientific validation of actual observations. Source root byte hashes preserved, unchanged TIFFs copied rather than hardlinked, one changed month removed only in owned staging, metadata-only ice limitation preserved. Full root suite and a single existing review agent are pending; real jobs have not been stopped or transitioned.

Ruling: closed registry with zero entries is allowed only when the inventory itself is empty (synthetic provider-explicit harmonized fixtures); all actual392 entries must match bound inventory/record bytes and validated calibration. Missing in-AOI ambiguous evidence still aborts catalogue reconstruction. Cost if wrong: accepting a claimed empty inventory cannot itself prove coverage; complete census normalization independently enforces every ambiguous source proof.
