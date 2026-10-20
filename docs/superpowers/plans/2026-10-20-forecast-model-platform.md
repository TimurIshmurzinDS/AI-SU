# Forecast Model Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ingest official weather-model products, publish exact per-run capabilities, and render time-aware forecast layers without a shared hard-coded horizon.

**Architecture:** Each provider adapter discovers a run manifest before any bounded acquisition. Grids are converted into versioned local artifacts while the DWH stores metadata/statistics, and FastAPI serves capability, tile, and bounded wind-vector contracts consumed by the map.

**Tech Stack:** Python 3.11/3.12, pytest, PostgreSQL, HTTPX, Xarray/CFGRIB, Rasterio, NumPy, FastAPI, COG/PNG/JSON

**Spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Global Constraints

- WeatherX/WeatherEx/Windy-like products are interaction references only; no proprietary endpoints or tiles are scraped.
- GFS, ECMWF IFS/AIFS, and ICON use separate registered official-source adapters.
- Discovered run manifests override baseline cycle/horizon defaults.
- Missing lead times are disabled, never interpolated into availability.
- Forecasts, observations, and satellite products remain visibly distinct.
- Lightning symbols require an explicit lightning/thunder field; CAPE is labelled convective potential.
- Raw and derived artifacts retain source URL, run time, valid time, checksum, processing profile, and units.

## Review Focus

- Latest nominal run is published late or partially: retain the previous complete run and mark freshness/partial state.
- Provider changes file naming or removes a lead: discovery rejects the inconsistent item without erasing previous artifacts.
- Accumulated precipitation resets or changes step: derive interval values from declared accumulation semantics, not naive subtraction across resets.
- Longitude uses 0–360 or the grid crosses Kazakhstan's antimeridian convention: normalise coordinates and clip correctly.
- A model/variable lacks a requested level: capability API returns unavailable reason and the frontend cannot request a tile.

---

### Task 1: Forecast domain and model capability registry

**Files:**
- Create: `AI-For-Energy-parser/src/forecast/models.py`
- Create: `AI-For-Energy-parser/src/forecast/registry.py`
- Create: `AI-For-Energy-parser/config/forecast_models.json`
- Test: `AI-For-Energy-parser/tests/test_forecast_registry.py`

**Interfaces:**
- Consumes: exact baseline values from the design spec.
- Produces: dataclasses `ForecastModel`, `ForecastRunManifest`, `ForecastVariable`, `ForecastAsset`, `ForecastArtifact`; `load_model_registry(path=None) -> dict[str, ForecastModel]`; `expected_lead_hours(model_id, cycle_hour) -> tuple[int, ...]` used only before discovery.

- [ ] **Step 1: Write failing registry tests** for GFS 00/06/12/18 and +384 h, IFS long/short cycles, AIFS +360 h, ICON cycle-dependent maxima, unique variable IDs, and rejection of unknown units/levels.
- [ ] **Step 2: Run the test** and expect missing forecast package.
- [ ] **Step 3: Implement immutable typed registry loading** with validation and no network calls.
- [ ] **Step 4: Run** `AI-For-Energy-parser/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider AI-For-Energy-parser/tests/test_forecast_registry.py` and expect PASS.
- [ ] **Step 5: Commit** `feat(forecast): define model capability registry`.

### Task 2: Forecast DWH schema and artifact catalogue

**Files:**
- Create: `AI-For-Energy-parser/src/dwh/forecast.py`
- Modify: `AI-For-Energy-parser/src/dwh/schema.py`
- Test: `AI-For-Energy-parser/tests/test_dwh_forecast.py`

**Interfaces:**
- Consumes: Task 1 dataclasses and immutable source assets.
- Produces: tables `dim_forecast_model`, `dim_forecast_variable`, `fact_forecast_run`, `fact_forecast_artifact`; views `vw_forecast_run_capabilities` and `vw_latest_forecast_runs`; `upsert_forecast_manifest(manifest, config=None) -> dict[str, int]`; `publish_forecast_artifact(asset, config=None) -> str`.

- [ ] **Step 1: Write failing DWH tests** for idempotent manifests, partial/complete states, exact lead arrays, artifact uniqueness, checksums, source units, and retention of a previous complete run.
- [ ] **Step 2: Run the focused test** and expect missing schema/loader.
- [ ] **Step 3: Add additive schema and loaders**; gridded cells stay outside PostgreSQL and artifact URIs must resolve beneath the configured forecast store.
- [ ] **Step 4: Run the focused test plus existing DWH schema/ID tests** and expect PASS.
- [ ] **Step 5: Commit** `feat(dwh): catalogue forecast runs and artifacts`.

### Task 3: Provider discovery adapters

**Files:**
- Create: `AI-For-Energy-parser/src/forecast/adapters/base.py`
- Create: `AI-For-Energy-parser/src/forecast/adapters/gfs.py`
- Create: `AI-For-Energy-parser/src/forecast/adapters/ecmwf.py`
- Create: `AI-For-Energy-parser/src/forecast/adapters/icon.py`
- Create: `AI-For-Energy-parser/tests/fixtures/forecast/`
- Test: `AI-For-Energy-parser/tests/test_forecast_adapters.py`

**Interfaces:**
- Consumes: Task 1 registry.
- Produces: protocol `ForecastAdapter.discover_runs(now) -> list[ForecastRunManifest]`, `discover_assets(run, variables, bbox) -> list[ForecastAsset]`, `acquire(asset, destination) -> Path`; implementations `GfsAdapter`, `EcmwfOpenDataAdapter`, `IconAdapter`.

- [ ] **Step 1: Write fixture-driven failing tests** for provider indexes, exact lead discovery, missing files, retries, bounded variables, source URL allowlists, checksum capture, and no acquisition during discovery.
- [ ] **Step 2: Run the test** and expect missing adapters.
- [ ] **Step 3: Implement adapters with HTTP timeouts, conditional requests, bounded concurrency, and provider-specific naming isolated inside each module.**
- [ ] **Step 4: Run adapter tests with network disabled**; expect PASS from saved official-format fixtures.
- [ ] **Step 5: Commit** `feat(forecast): discover official model runs`.

### Task 4: Bounded grid processing and map products

**Files:**
- Create: `AI-For-Energy-parser/src/forecast/processing.py`
- Create: `AI-For-Energy-parser/src/forecast/products.py`
- Create: `AI-For-Energy-parser/requirements-forecast.txt`
- Test: `AI-For-Energy-parser/tests/test_forecast_processing.py`
- Test fixtures: `AI-For-Energy-parser/tests/fixtures/forecast/sample_grid.nc`

**Interfaces:**
- Consumes: acquired Task 3 assets and Kazakhstan bounding geometry.
- Produces: `open_normalized_grid(path, asset) -> xr.Dataset`, `build_scalar_product(dataset, variable, valid_time, output_root) -> ForecastArtifact`, `build_wind_product(dataset, u_variable, v_variable, valid_time, output_root) -> ForecastArtifact`, `build_cyclone_candidates(dataset, valid_time, output_root) -> ForecastArtifact`.

- [ ] **Step 1: Write failing processing tests** for 0–360 longitude conversion, Kazakhstan clipping, unit conversion, nodata, accumulated-precipitation reset, wind magnitude/direction, soil-depth metadata, cyclone pressure-minimum/vorticity thresholds and derived labelling, deterministic checksum, and preservation of source grid values.
- [ ] **Step 2: Run the focused test** and expect missing processing functions/dependencies.
- [ ] **Step 3: Implement COG scalar output and bounded/downsampled wind JSON** with versioned processing profile and atomic finalisation.
- [ ] **Step 4: Run processing tests** and inspect generated metadata, dimensions, extent, and checksum; expect PASS.
- [ ] **Step 5: Commit** `feat(forecast): build bounded weather map products`.

### Task 5: Capability, tile, and vector APIs

**Files:**
- Create: `backend/weather/__init__.py`
- Create: `backend/weather/service.py`
- Create: `backend/weather/routes.py`
- Create: `backend/weather/test_weather_api.py`
- Modify: `backend/api.py`

**Interfaces:**
- Consumes: Task 2 views and Task 4 artifact files.
- Produces: `forecast_capabilities() -> dict`, `render_forecast_tile(run_id, variable_id, valid_time, z, x, y) -> bytes`, `wind_vectors(run_id, variable_id, valid_time, bbox, density) -> dict`; routes from section 10 of the spec.

- [ ] **Step 1: Write failing API tests** for exact model/run/lead arrays, partial runs, unavailable reasons, invalid path traversal, tile cache keys, missing artifacts, bounded vector density, ETag, and stale-run metadata.
- [ ] **Step 2: Run** `python -m pytest -q -p no:cacheprovider backend/weather/test_weather_api.py` and expect missing package/routes.
- [ ] **Step 3: Implement authenticated read routes** with allowlisted IDs, server-controlled artifact roots, cache headers, and transparent PNG for nodata-only tiles.
- [ ] **Step 4: Run weather and backend readiness tests** and expect PASS.
- [ ] **Step 5: Commit** `feat(api): serve forecast capabilities and products`.

### Task 6: Forecast acquisition CLI and scheduler

**Files:**
- Create: `AI-For-Energy-parser/src/cli_forecast.py`
- Modify: `AI-For-Energy-parser/src/cli.py`
- Create: `AI-For-Energy-parser/tests/test_forecast_pipeline.py`
- Modify: `backend/agent_hub/scheduler.py`
- Modify: `.env.example`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces: `forecast-discover`, `forecast-sync`, and `forecast-audit` commands; `sync_forecast_run(model_id, run_time=None, variables=None, *, apply=False) -> dict`; optional scheduled sync controlled by `FORECAST_SYNC_ENABLED=false` by default.

- [ ] **Step 1: Write failing orchestration tests** for dry-run, idempotent restart, interrupted download recovery, partial publication, retention, disabled scheduler, and selection of the latest complete run.
- [ ] **Step 2: Run the focused test** and expect missing CLI/pipeline.
- [ ] **Step 3: Implement the bounded pipeline** with temporary files, atomic rename, per-run lock, configurable storage quota, and no implicit large download on application startup.
- [ ] **Step 4: Run forecast tests, `compileall`, and a fixture-backed end-to-end manifest → product → capability test; expect PASS.**
- [ ] **Step 5: Commit** `feat(forecast): orchestrate model synchronization`.

### Task 7: Live-source contract smoke test

**Files:**
- Create: `scripts/smoke_forecast_sources.py`
- Create: `docs/forecast_sources.md`
- Modify: `scripts/validate_release.py`

**Interfaces:**
- Consumes: registered adapters and environment network access.
- Produces: read-only `--discover-only` smoke output with source URL, latest run, lead count, first/last valid time, variables, and contract drift errors.

- [ ] **Step 1: Add a test around saved smoke output** proving credentials/URLs are redacted and contract drift fails clearly.
- [ ] **Step 2: Run the smoke unit test** and expect failure before the script exists.
- [ ] **Step 3: Implement the read-only smoke command and documentation**; it downloads no grids unless an explicit bounded integration flag is provided.
- [ ] **Step 4: Run fixture smoke in CI mode and one manually approved live discovery against each enabled official provider; record timestamps, not payloads.**
- [ ] **Step 5: Commit** `test(forecast): verify official source contracts`.

