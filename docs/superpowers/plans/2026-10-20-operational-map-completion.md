# AI-SU Operational Map Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the nationwide AI-SU operational water map with all eight basins, semantic/aggregated map symbols, real layer controls, Kazakhstan-wide ingestion, GFS+AIFS operations, satellite products, and a verified portable container release.

**Architecture:** Keep the existing FastAPI/React/Leaflet and evidence contracts, but split visual policy into pure tested modules and make the map render geometry-first. Extend the existing registry-driven parser and forecast adapters through explicit national orchestration rather than a second ingestion stack.

**Tech Stack:** React 19, TypeScript 6, Leaflet 1.9, Node test runner, Playwright, FastAPI, Python 3.11+, pytest, PostgreSQL/DWH, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-10-20-operational-map-completion-design.md`

## Global Constraints

- Product heading remains exactly `AI-SU`.
- Retain the current blue/cyan/green/amber colour family without gradients, glass-heavy decoration, or generic circular asset markers.
- Only source-backed layers may be described as available; degraded sources expose blockers.
- The viewport and interactive geography remain constrained to Kazakhstan.
- GitHub and Hugging Face remote operations are forbidden until the user supplies new tokens.
- Private `.env` may be included only in the private transfer bundle, never committed or baked into the image.

## Review Focus

- A valid eight-feature response with complex MultiPolygons must still render eight labels and selectable paths — covered in Task 1 basin visual tests and Task 2 E2E.
- Dense co-located point assets must not disappear or create thousands of DOM nodes — covered in Task 1 LOD tests and Task 2 performance E2E.
- A source outage must keep controls usable and show a blocker rather than an enabled empty layer — covered in Task 2 degraded E2E and Task 3 plan tests.
- Partial GFS/AIFS runs must expose only discovered times and preserve the prior nearest valid selection — covered in Task 4 orchestration and existing state tests.
- A portable offline bundle must start without GitHub/HF access and retain persistent data — covered in Task 6 clean-host smoke and bundle verifier.

---

### Task 1: Semantic map grammar and national level of detail

**Files:**
- Create: `frontend/src/features/map/semanticSymbols.ts`
- Create: `frontend/src/features/map/semanticSymbols.test.mjs`
- Create: `frontend/src/features/map/basinVisuals.ts`
- Create: `frontend/src/features/map/basinVisuals.test.mjs`
- Modify: `frontend/src/features/map/renderBudget.ts`
- Modify: `frontend/src/features/map/renderBudget.test.mjs`
- Modify: `frontend/src/features/map/markers.ts`

**Interfaces:**
- Produces: `semanticFeatureSymbol(feature, selected): SemanticSymbol`, `basinVisual(id, selected): BasinVisual`, and `buildDisplayItems(features, categories, bounds, zoom, selectedId): DisplayItem[]`.
- Consumes: existing `MapFeature` and Kazakhstan viewport contracts.

- [ ] Write failing tests proving every operational category has a non-circle semantic symbol, the eight basins have stable distinct styles, physical geometries suppress representative points, low zoom aggregates dense assets, and selected assets survive aggregation.
- [ ] Run `npm run test:map` and confirm the new assertions fail for missing interfaces/current circle policy.
- [ ] Implement the pure symbol, basin visual, and LOD modules with deterministic typed aggregation.
- [ ] Run `npm run test:map` and confirm all unit tests pass.
- [ ] Commit with `feat(map): add semantic national map grammar`.

### Task 2: Geometry-first workbench, eight visible basins, regions, and real layer rail

**Files:**
- Create: `frontend/src/features/map/OperationalLayerRail.tsx`
- Create: `frontend/src/features/map/operationalLayers.ts`
- Create: `frontend/src/features/map/operationalLayers.test.mjs`
- Modify: `frontend/src/pages/Map.tsx`
- Modify: `frontend/src/pages/Map.css`
- Modify: `frontend/src/features/map/map-workbench.css`
- Modify: `frontend/e2e/map-workbench.spec.ts`
- Modify: `frontend/e2e/map-performance.spec.ts`

**Interfaces:**
- Consumes: Task 1 `DisplayItem`, `SemanticSymbol`, and `BasinVisual`.
- Produces: a grouped operational layer rail and Leaflet layers for all basins, basin labels, regions, river/water geometries, semantic assets, typed aggregates, forecasts, satellite products, and relations.

- [ ] Add failing unit/E2E assertions for eight permanent basin labels, region toggling, grouped layer headings, absence of generic asset circles, semantic HPP/gauge symbols, national aggregates, and river selection.
- [ ] Run targeted tests and record failures against the current monolithic controls/circle renderer.
- [ ] Replace object circle rendering with geometry-first `L.geoJSON` plus `L.marker`/`DivIcon`, render basin labels and distinct fills, load administrative regions, and connect the grouped rail to existing real state.
- [ ] Rework layout/CSS for a map-dominant desktop console and responsive drawers without changing the colour family.
- [ ] Run map unit, performance, E2E, build, and lint commands; confirm pass.
- [ ] Commit with `feat(map): rebuild national operational workbench`.

### Task 3: Kazakhstan-wide water and hydropower source plan

**Files:**
- Modify: `AI-For-Energy-parser/src/importers/kz_hydro_registry.py`
- Modify: `AI-For-Energy-parser/src/orchestration/all_sources.py`
- Modify: `AI-For-Energy-parser/src/orchestration/registry_ingest.py`
- Modify: `AI-For-Energy-parser/src/sources/registry.json`
- Modify: `AI-For-Energy-parser/tests/test_v14_5p_kz_hydro_registry.py`
- Create: `AI-For-Energy-parser/tests/test_national_water_source_plan.py`
- Modify: `AI-For-Energy-parser/tests/test_kazakhstan_water_coverage.py`

**Interfaces:**
- Produces: `is_scope_row(row)` as a Kazakhstan-wide hydropower filter and an auditable plan containing national water/reference/satellite stages.
- Consumes: existing source registry, national scope helpers, and idempotent registry ingestion commands.

- [ ] Write failing tests accepting HPP rows from eastern/western/northern Kazakhstan, rejecting foreign/non-HPP rows, and asserting national source stages plus explicit optional blockers.
- [ ] Run the targeted parser tests and confirm legacy regional scope/source-plan failures.
- [ ] Switch the legacy importer to the national scope helper, add national aliases without fabricating basin identity, and extend orchestration/registry descriptions to country scope.
- [ ] Run targeted tests, then the full parser suite.
- [ ] Commit with `feat(parser): run water ingestion at Kazakhstan scope`.

### Task 4: Separate Weather forecast workspace and thematic catalogue

**Files:**
- Create: `frontend/src/pages/WeatherForecast.tsx`
- Create: `frontend/src/pages/WeatherForecast.css`
- Create: `frontend/src/features/weather/themes.ts`
- Create: `frontend/src/features/weather/themes.test.mjs`
- Create: `frontend/e2e/weather-forecast.spec.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/AppLayout.tsx`
- Modify: `frontend/src/i18n/locales/ru.ts`
- Modify: `frontend/src/i18n/locales/kk.ts`
- Modify: `frontend/src/i18n/locales/en.ts`
- Modify: `frontend/package.json`

**Interfaces:**
- Produces: `/weather`, `weatherThemesForRun(run): WeatherTheme[]`, and a Kazakhstan-bounded weather map using existing forecast raster/vector/timeline contracts.
- Consumes: Task 1 basin visuals, existing `ForecastControls`, `ForecastTimeline`, `ForecastRasterLayer`, `ForecastLegend`, `WindParticleLayer`, and `/api/weather/capabilities`.

- [ ] Write failing unit/E2E tests for the navigation route, Weather/Soil/Fire/Snow/Hydrometeorology themes, variable-driven availability, GFS/AIFS horizon changes, timeline, legend, and wind rendering.
- [ ] Run targeted tests and confirm the route/theme interfaces are absent.
- [ ] Implement the separate map-first workspace, theme rail, model/run/variable controls, source-aware unavailable states, Kazakhstan boundary/basin context, forecast tiles, wind particles, and bottom timeline.
- [ ] Run weather unit/E2E/build/lint and confirm pass.
- [ ] Commit with `feat(weather): add thematic forecast workspace`.

### Task 5: Operational GFS and AIFS synchronization

**Files:**
- Create: `AI-For-Energy-parser/src/orchestration/forecast_sync.py`
- Create: `AI-For-Energy-parser/tests/test_forecast_sync_plan.py`
- Modify: `AI-For-Energy-parser/src/cli_forecast.py`
- Modify: `docker-compose.yml`
- Modify: `.env.container.example`
- Modify: `docs/forecast_sources.md`

**Interfaces:**
- Produces: `build_forecast_sync_plan(models, profile): list[ForecastSyncStage]` and a scheduler command that invokes existing `forecast-sync` for bounded GFS/AIFS variable profiles.
- Consumes: existing official adapters, manifest/artifact publication, storage quotas, and model-specific capability API.

- [ ] Write failing tests for GFS+AIFS default stages, bounded variables, independent failure reporting, dry-run safety, and exact model IDs.
- [ ] Run targeted tests and confirm the orchestration interface is absent.
- [ ] Implement the scheduler/orchestration, CLI registration, and opt-in Compose `live-data` service without embedding credentials.
- [ ] Run forecast adapter/orchestration/API tests and the offline provider-contract smoke.
- [ ] Commit with `feat(forecast): schedule bounded GFS and AIFS products`.

### Task 6: Satellite, fire-observation, and layer availability integration

**Files:**
- Modify: `frontend/src/features/map/SatellitePanel.tsx`
- Modify: `frontend/src/features/map/satelliteProducts.ts`
- Modify: `frontend/src/features/map/satelliteProducts.test.mjs`
- Modify: `backend/eo/routes.py`
- Modify: `backend/eo/test_*` (target existing satellite catalogue tests)
- Modify: `scripts/validate_release.py`

**Interfaces:**
- Produces: global and selected-object satellite layer availability with date/quality/provenance, optional observed-active-fire products with explicit source blockers, plus release validation for eight basins, GFS, AIFS, national source stages, and semantic symbols.
- Consumes: existing artifact-backed satellite catalogue/comparison endpoints and Task 2 layer rail.

- [ ] Add failing tests for global catalogue visibility, selected-object filtering, separation of forecast fire danger from observed active-fire products, explicit blockers, and release validation gates.
- [ ] Run targeted frontend/backend validation tests and observe failures.
- [ ] Connect catalogue availability into the layer rail and strengthen release validation without inventing products.
- [ ] Run satellite acceptance, backend tests, and release validator.
- [ ] Commit with `feat(satellite): expose operational map products`.

### Task 7: Whole-project verification and portable release

**Files:**
- Modify: `README.md`
- Regenerate: private transfer bundle under `transfer/AI-SU-private-<revision>`

**Interfaces:**
- Consumes: Tasks 1–6 and existing offline packaging/verification scripts.
- Produces: clean commit, rebuilt application image, source ZIP, model/data packages, private `.env`, checksummed manifest, and one-command launchers.

- [ ] Run frontend unit/E2E/build/lint, backend tests, full parser suite, forecast/source smoke, and release validation.
- [ ] Build the production image and run the clean-host core persistence smoke.
- [ ] Update the operator README with normal offline startup and optional `live-data` GFS+AIFS refresh.
- [ ] Commit with `docs(release): document national operations startup`.
- [ ] Generate a new revision-named private bundle, run its root verifier and launcher dry-run, and verify every manifest checksum.
- [ ] Run the whole-branch review, fix all Critical/Important findings with RED→GREEN tests, and re-run the complete suite.

