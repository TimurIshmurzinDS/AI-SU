# National Open Water Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Добавить общий проверяемый конвейер спутникового наполнения для выбранных водных объектов Казахстана и одну итоговую ZIP-добавку, не меняя переданный архив Иле–Балхаша.

**Architecture:** Новый versioned registry v2 связывает существующие canonical entities с проверенными AOI. Планировщик кампании переиспользует archive_jobs, а чтение/отчёты расширяются через явную entity/component привязку с адаптером v1. Чтение не запускает загрузки; исполнение ограничено диском, числом объектов, тайлов и workers.

**Tech Stack:** Существующие Python/pytest, Shapely/PyProj/Rasterio, argparse, PostgreSQL/GIS registry, React/Leaflet/Playwright. Без новой модели или обязательного облачного сервиса.

**Spec:** [Утверждённый проект](../specs/2026-10-27-national-open-water-design.md).

## Global Constraints

- Сначала выбранные объекты: Есентай, Урал/Жайық, Сырдарья; массовое скачивание страны не запускать.
- Архив Иле–Балхаша, v1 registry и существующие job IDs не переписывать. Два canonical entity_id и три старые серии сохраняются.
- Нет независимых меток — нет заявления подтверждённой точности; остаётся COMPUTED_UNVALIDATED.
- Не смешивать геометрию линии/поискового коридора и физическую водную поверхность; no-data/недостаточное разрешение не равны нулю.
- Урал/Сырдарья обрезаются по версионированной source-backed границе Казахстана, не bbox.
- Первый реальный запуск новых объектов: май 2024, по одному месяцу. Автоматического трёхлетнего backfill нет.
- Авторский безопасный стартовый профиль: максимум 3 объекта в кампании, 4_000_000_000 bytes на её новые выходы, 20 tile tasks за вызов run, 1 worker; resolution=10 м, tile_pixels=600. Явный иной бюджет допускается только в новом плане и показывается до исполнения.
- Пользователь запретил мусорные копии/worktrees: работать в текущем dirty tree, не коммитить и не включать чужие изменения целиком.
- Итог — одна ZIP-добавка, без старого большого архива и модели. Публичный сервер этим планом без проверки кандидата не менять.

## Review Focus

- Одинаковое название и relation/way фрагменты не должны создавать ложное полное соответствие entity/геометрии — Task 1.
- Частичный или неточный country clip не должен подписываться полным Казахстаном — Task 1.
- Квоты кампании должны применяться ко всем jobs и служебным файлам, в том числе после resume — Task 2.
- Один общий scope у двух новых рек не должен позволять чужую маску/ряд или геометрию — Task 3.
- Без пригодного пространственного разрешения малой реки не публиковать точную площадь или ложный ноль — Tasks 1, 3, 4.

## File Structure

- `backend/eo/national_registry.py`: v2 validation/load, exact canonical/entity/component lookup, resolution suitability.
- `backend/eo/national_inventory.py`: read-only DWH/GIS/source inventory, source hashes, ambiguity/blocker records; не новый импортёр выдуманных entity.
- `backend/eo/national_campaign.py`: immutable plan, campaign quotas, bounded resumable execution through archive_jobs.
- `backend/eo/national_cli.py`: catalog/plan/run/status/cancel/publish argparse interface.
- `backend/eo/archive_analysis.py`, `routes.py`, `surface_area.py`: совместимое entity-aware чтение и подключение к агенту, без фонового processing.
- `backend/resources/national-open-water/`: compact source-backed registry and inventory, не полный 251 МБ OSM-каталог.
- `frontend/src/features/surfaceArea/`: имена, scope/resolution/coverage states для новых объектов, тот же интерактив.
- `tests/test_national_open_water_*.py`, `frontend/e2e/national-open-water.spec.ts`: contracts, настоящие маленькие растры и browser fixtures.
- `scripts/package_national_open_water.py`, `scripts/install_national_open_water_addon.py`, `docs/INSTALL_NATIONAL_OPEN_WATER_RU.md`: одна проверенная поставка и fail-closed внедрение.

### Task 1: Реальная инвентаризация и проверяемый registry v2

**Files:** Create `backend/eo/national_inventory.py`, `backend/eo/national_registry.py`, `tests/test_national_open_water_registry.py`; generated compact inventory under `release/national-open-water-inventory-20261027/`.

**Interfaces:** `inventory_entities(entity_ids: list[str], *, entity_reader, spatial_reader) -> dict`; `build_national_registry(records: list[dict], *, country_boundary: dict, version: str) -> dict`; `load_national_registry(path: Path) -> dict`; `resolve_registry_entity(registry: dict, query: str) -> dict` returns RESOLVED/AMBIGUOUS/NOT_REGISTERED, never guessed identity. Record: entity_id, entity_type, label, aliases, canonical_binding, components, resolution_suitability. Component: component_id, geometry, geometry_sha256, role, source, limitations, country_clip, completeness evidence, analysis policy. Entity IDs follow existing `ent_*` contract.

- [x] RED: valid Ural-like geometry west of 70E is accepted by v2; foreign geometry/country SHA mismatch/centroid are rejected; same name with two canonical IDs remains ambiguous; duplicate component and relation/way fragment do not imply complete river; missing canonical binding does not generate a new entity ID.
- [x] Run `python -m pytest -q tests/test_national_open_water_registry.py` with unique workspace `--basetemp`; confirm named RED assertions.
- [x] Implement pure registry validation using existing canonical geometry/provenance conventions; v1 functions and fixed required scopes remain unchanged. Verify country geometry/provenance before clipping. Unknown completeness/resolution stays unknown, not promoted.
- [x] Inventory canonical records via parameterized read-only DWH lookup and GIS source bindings. Existing OSM resource contains exact relations: Esentai `relation/3953832`, Ural `relation/214415`, Syr Darya `relation/1206456`; these are source references, not canonical IDs or proof of completeness. Prefer reviewed explicit identity links; preserve unresolved candidates with blockers.
- [x] GREEN + existing AOI-registry tests. Save source SHA, selected canonical IDs, geometry extents, completeness/resolution evidence and remaining blockers; no raster download or source archive mutation.

### Task 2: Один bounded plan/run workflow для объекта и списка

**Files:** Create `backend/eo/national_campaign.py`, `backend/eo/national_cli.py`, `tests/test_national_open_water_campaign.py`; minimally extend `archive_jobs.py` provenance only for new v2 jobs.

**Interfaces:** `plan_campaign(registry: dict, *, entity_ids: list[str], start: str, end: str, max_output_bytes: int = 4_000_000_000, resolution_m: int = 10, tile_pixels: int = 600) -> dict`; `save_campaign(plan: dict, root: Path) -> Path`; `run_campaign(path: Path, *, max_tiles: int = 20, workers: int = 1, archive=None, reader=None) -> dict`; `campaign_status(path: Path) -> dict`; `cancel_campaign(path: Path) -> dict`. Stable plan hashes include exact IDs, components, boundaries, parameters and budget.

- [x] RED: plan is offline and starts zero requests; duplicate entity IDs are rejected; >3 objects without explicit new limit rejected; invalid/cross-year dates fail existing five-year limits; projected total across two jobs above quota fails before writing; resume honours already occupied campaign bytes and remaining per-call tile tasks; cancelled campaign resumes only explicitly; no duplicate worker ownership.
- [x] Run focused RED suite, then implement plan/CLI and bounded delegation to existing archive_jobs create/run/status/cancel/publish. Keep grid/math unchanged; add canonical entity binding to new job provenance. Do not mutate v1 jobs to add it.
- [x] CLI: `python -m backend.eo.national_cli catalog --registry FILE`; `plan --registry FILE --entity-id ID [repeat] --start DATE --end DATE --root NEW_ROOT --max-output-gb 4`; `run CAMPAIGN --max-tiles 20 --workers 1`; `status`, `cancel`, `publish`. Plan creates only small deterministic metadata, never hidden raster downloads.
- [x] GREEN: actual small-raster tests execute two distinct entities with shared scope, stop/resume under total quota, verify sources/masks, and preserve observed zero versus no-data. Add a subprocess CLI no-network test. Record exact disk accounting policy and scope of any HTTP-range source cache in returned plan.

### Task 3: Entity-aware чтение, геометрия и отчёты без hard-coded национальных имён

**Files:** Modify `backend/eo/archive_analysis.py`, `backend/eo/routes.py`, `backend/eo/surface_area.py`, `frontend/src/features/surfaceArea/model.ts`, `SurfaceAreaAttachment.tsx`; create `tests/test_national_open_water_analysis.py`, `frontend/e2e/national-open-water.spec.ts`.

**Interfaces:** Extend `analyze_archive_surface_area(entity_id, start, end, *, root=..., registry: dict | None = None) -> dict`; v1 adapter maps current IDs/scopes exactly. New jobs selected by canonical entity+registered component+AOI SHA, not scope alone. National registry location is deployment configuration, never arbitrary user-supplied filesystem path in API.

- [x] RED: two entities with same generic river scope cannot read each other's jobs/masks/AOI; wrong entity/geometry checksum gets404; unregistered ID returns explicit NOT_REGISTERED/NO_DATA contract; v1 two entities/three series/111 rows remain unchanged.
- [x] RED: natural registered aliases resolve only through exact/unique catalogue matches, including Ural/Жайық and Syr Darya; ambiguous aliases require selection. Chat reads start zero jobs. Existing Ili splitting remains only for Ili, not other rivers.
- [x] Implement general registry lookup, registered-name extraction in existing surface-area request path, and existing authenticated geometry/analysis endpoints. Preserve separately versioned series, mask SHA pinning, month eligibility, no causal/volume inference. No raw SQL or paths from user text.
- [x] Implement resolution/coverage messages in existing attachment. `INSUFFICIENT_SPATIAL_RESOLUTION` produces no fabricated precise area; unknown suitability remains explicit. Data-not-processed state is not an empty successful measurement. No second parallel UI/workbench.
- [x] GREEN: complete backend tests, all frontend node tests, production build and real Chrome fixture flow for arbitrary new entity: date → pinned mask → exact selected CSV → close/reopen. Include close during active map transition; production Leaflet teardown issue from server must be reproduced and fixed, not hidden by waiting or filtering errors.

### Task 4: Проверка первых реальных объектов и ограниченных месяцев

**Files:** Generated `release/national-open-water-pilot-20261027/`; compact registry records under `backend/resources/national-open-water/`; acceptance checks in `tests/test_national_open_water_acceptance.py`.

**Consumes:** Registry Task1, immutable campaign Task2, read/report Task3. **Produces:** Per-object factual inventory, actual real-scene month results where supported, complete provenance/masks/quality, explicit blockers where not supported; never pretend synthetic fixtures are real observations.

- [x] Before downloads, verify selected canonical IDs, geometry sources/SHA, national clip, actual bounds and suitability for all three objects. If DWH or verified geometry is missing, finish inventory with the blocker; do not invent records. Do not use river bbox as shoreline. **Outcome:** inventory records all six unresolved candidate IDs, zero registered analytical geometries, and reference-only OSM lines; download/run gates remain closed.
- [ ] Create and inspect one-month plans for May2024. Run within approved 4GB/3-object/20-task/1-worker profile, resumably. Do not automatically increase limits or expand to full-country/three-year processing. Existing frozen Ili–Balkhash ZIP must retain its SHA.
- [ ] For every completed month independently recompute pixel/classification denominators and area in equal-area CRS, confirm exact tile set and valid/unknown accounting, real source URLs/acquisition dates/radiometric provenance and PNG masks. Source failure, cloud, ice or unsupported narrow river remains an explicit limitation.
- [ ] Real HTTP/browser acceptance for available new records: map/date/selected CSV/persist/reopen and no page errors. Missing high-resolution reference/independent labels is a scientific-validation blocker, not a reason to relabel status as validated.
- [ ] Record supported versus blocked objects and remaining work. Do not tick “all selected objects ready” if Esentai or national geometry cannot be evidenced. Only after pilot acceptance plan later backfill as a separate explicit campaign with displayed budget.

### Task 5: Одна проверенная ZIP-добавка и внедрение без регрессии сервера

**Files:** Create `scripts/package_national_open_water.py`, `scripts/install_national_open_water_addon.py`, `docs/INSTALL_NATIONAL_OPEN_WATER_RU.md`, `tests/test_national_open_water_bundle.py`; final unique ZIP under `release/`, source overlay as narrow patches/manifests, not blind file overwrite.

**Interfaces:** `build_bundle(manifest: dict, output: Path) -> dict`; installer CLI `--bundle FILE --target ROOT --dry-run` plus explicit apply. Validate ZIP paths/symlinks/duplicates, payload SHA and runtime compatibility before mutations. No sudo password/token in artifact or command history.

- [ ] RED: bundle rejects unsafe ZIP paths, hash mismatch, foreign registry binding, missing runtime capability, insufficient target disk and incompatible server source; dry-run performs zero writes; failed install preserves active data/previous manifest. No overwrite of immutable prior releases.
- [ ] Implement exclusive ZIP creation with whitelist and hashes. Include only required new runtime source/data/evidence/guide; omit old 267MB data ZIP, 251MB OSM national source dump, local model, caches and secrets. Include compact source-backed extracts with required attribution and evidence, not evidence-free geometry.
- [ ] Guide identifies confirmed integrity/provenance versus unvalidated scientific accuracy, per-object coverage, exact install command/preconditions, verification, rollback and how to plan another Kazakhstan object. Runtime/registry compatibility is checked; no destructive restore/reimport or silent replacement of server-only fixes.
- [ ] Test full dry-run/install/rollback on an authorized isolated Linux environment; no Docker socket host-control test without explicit approval. If that environment is unavailable, retain installation gate as not verified rather than claim one-command success.
- [ ] Run release secret/path scan, unzip CRC, verify every payload SHA, and test using extracted deliverable. Record real byte size and preserve final ZIP unchanged. Ship one final ZIP only once acceptance scope and remaining blockers are honestly represented.

## Execution and checkpoints

Native/in-place execution is the low-overhead recommendation for this tightly coupled existing code, with one final independent review and focused reviews for identity/budget boundaries. No new worktrees or broad commits. User approved the design and instructed continuation; publish this implementation plan for review before starting its product changes, as required by writing-plans.

Plan self-review: every spec section maps to Tasks1–5; exact shared interfaces above are used consistently. Unknown real canonical bindings and resolution are deliberate inventory outcomes, not placeholders to bypass. No requirement is considered achieved by passing synthetic tests alone.
