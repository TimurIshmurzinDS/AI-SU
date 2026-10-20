# Satellite Products Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the current technical EO controls into entity-linked, time-aware satellite products that hydrologists can compare with observations and forecasts.

**Architecture:** Preserve the existing safe EO ingestion and artifact pipeline, add an application-facing satellite product catalogue, and join artifacts to canonical water objects and map selections. Provider diagnostics move to system settings while the map displays only usable products, quality, dates, change metrics, and actionable blockers.

**Tech Stack:** Python, FastAPI, PostgreSQL, existing EO/STAC pipeline, GeoJSON/COG, React, TypeScript, Leaflet, Playwright

**Spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Global Constraints

- UI copy uses `Satellite products`, not `EO`, for analyst-facing controls.
- A scene footprint, analysis zone, water mask, physical waterbody polygon, and surface-area observation remain distinct.
- Surface area is never labelled volume without a source-backed area–volume relationship.
- Provider/STAC/S3/backend diagnostics belong in Settings/System status, not the layer catalogue.
- Every satellite product shows acquisition time, processing method/version, cloud/valid-pixel quality, scientific validation state, and provenance.
- Unvalidated or unusable artifacts are not enabled as normal map layers.

## Review Focus

- Product is linked to an obsolete canonical entity ID: resolve alias/redirect or show an explicit orphan blocker.
- Multiple scenes on the same date differ in cloud/coverage: rank deterministically and let provenance show the choice.
- AOI exists but raster access is unavailable: existing published products remain readable while new processing is marked unavailable.
- Water mask has low valid-pixel coverage: show quality warning and exclude it from trusted change calculations.
- A river corridor product is selected: label it as a bounded analysis corridor, never the full river area.

---

### Task 1: Application-facing satellite product catalogue

**Files:**
- Create: `backend/eo/products.py`
- Create: `backend/eo/test_products.py`
- Modify: `backend/eo/routes.py`
- Modify: `AI-For-Energy-parser/src/dwh/schema.py`

**Interfaces:**
- Consumes: current EO entities, scenes, runs, observations, and derived artifacts.
- Produces: `satellite_product_catalog(entity_id=None, bbox=None, start=None, end=None) -> dict`, `satellite_product(product_id) -> dict`; routes `/api/eo/products` and `/api/eo/products/{product_id}`.

- [ ] **Step 1: Write failing catalogue tests** for usable-only default, entity/bbox/time filtering, quality fields, scene/AOI/water-mask role separation, orphan blocker, and stable product ID.
- [ ] **Step 2: Run** `python -m pytest -q -p no:cacheprovider backend/eo/test_products.py` and expect missing product service/routes.
- [ ] **Step 3: Implement read-only catalogue projection** over existing persisted records; do not duplicate artifacts or trigger processing from a read.
- [ ] **Step 4: Run product and existing EO route/import/validation tests; expect PASS.**
- [ ] **Step 5: Commit** `feat(eo): publish satellite product catalogue`.

### Task 2: Satellite/observation comparison contract

**Files:**
- Create: `backend/eo/comparison_service.py`
- Create: `backend/eo/test_comparison_service.py`
- Modify: `backend/eo/routes.py`

**Interfaces:**
- Consumes: satellite products, canonical entity observation series, and proven station relations.
- Produces: `compare_satellite_product(product_id, *, parameter=None, tolerance_hours=72) -> dict`; route `/api/eo/products/{product_id}/comparison`.

- [ ] **Step 1: Write failing tests** for same-entity and proven-station joins, tolerance windows, insufficient sample size, low valid-pixel exclusion, correlation caveat, and no causality wording.
- [ ] **Step 2: Run the focused test** and expect missing comparison service.
- [ ] **Step 3: Implement deterministic temporal joins and summary statistics** with explicit sample size, time range, station identity, evidence state, and exclusions.
- [ ] **Step 4: Run comparison and existing EO comparison tests; expect PASS.**
- [ ] **Step 5: Commit** `feat(eo): compare satellite and hydrology evidence`.

### Task 3: Map satellite layer adapter

**Files:**
- Create: `frontend/src/features/map/SatelliteProducts.tsx`
- Create: `frontend/src/features/map/satelliteProducts.ts`
- Create: `frontend/src/features/map/satelliteProducts.test.mjs`
- Modify: `frontend/src/api/map.ts`
- Modify: `frontend/src/features/map/KazakhstanMap.tsx`
- Modify: `frontend/src/features/map/ObjectInspector.tsx`

**Interfaces:**
- Consumes: Tasks 1–2 product APIs and workbench layer state.
- Produces: `buildSatelliteLayers(catalogue) -> LayerDefinition[]`, `rankSatelliteProducts(products) -> SatelliteProduct[]`, map overlay and inspector comparison panel.

- [ ] **Step 1: Write failing adapter tests** for product ranking, unusable/low-quality states, same-day scenes, river-corridor wording, time selection, and provenance fields.
- [ ] **Step 2: Run the pure test** and expect missing module.
- [ ] **Step 3: Implement satellite group integration** so selecting a product updates the shared time context without exposing provider internals.
- [ ] **Step 4: Add Playwright assertions** for product activation, legend/date/quality, entity linkage, comparison caveat, and absence of raw EO/STAC/S3 copy; run build/tests and expect PASS.
- [ ] **Step 5: Commit** `feat(map): integrate satellite water products`.

### Task 4: Move provider diagnostics to system settings

**Files:**
- Create: `frontend/src/components/settings/SatelliteProviderStatus.tsx`
- Modify: `frontend/src/pages/Settings.tsx`
- Modify: `frontend/src/pages/Map.tsx`
- Modify: `frontend/src/api/account.ts`
- Test: `frontend/e2e/map-workbench.spec.ts`

**Interfaces:**
- Consumes: existing `/api/eo/status` operator contract.
- Produces: settings-only diagnostic component with configured/enabled/catalogue/raster stages and safe failure details.

- [ ] **Step 1: Add failing UI assertions** that provider status appears for authorised settings users and never in the map catalogue/object inspector.
- [ ] **Step 2: Run the focused UI tests** and expect failures from the current map status panel.
- [ ] **Step 3: Move and rewrite the diagnostic UI** without changing backend security or leaking credentials/keys.
- [ ] **Step 4: Run frontend build, settings tests, map tests, and satellite acceptance E2E; expect PASS.**
- [ ] **Step 5: Commit** `refactor(eo): move provider diagnostics out of map`.

### Task 5: Nationwide satellite coverage audit

**Files:**
- Create: `AI-For-Energy-parser/src/audit/satellite_product_coverage.py`
- Create: `AI-For-Energy-parser/tests/test_satellite_product_coverage.py`
- Modify: `AI-For-Energy-parser/src/cli.py`
- Modify: `docs/earth_observation_qgis.md`

**Interfaces:**
- Consumes: eight basin entities, canonical water entities, AOIs, scenes, products, and blockers.
- Produces: `audit_satellite_coverage(...) -> dict` and CLI command `satellite-coverage-audit` with basin/entity/product/quality/blocker counts.

- [ ] **Step 1: Write failing audit tests** for all eight basins, zero-coverage basins, duplicate artifacts, orphan products, missing AOI, provider unavailable, and no false readiness.
- [ ] **Step 2: Run the focused test** and expect missing audit.
- [ ] **Step 3: Implement read-only coverage reporting** with separate counts for AOI-ready, discovered scenes, processed products, usable products, and scientifically validated products.
- [ ] **Step 4: Run EO/parser tests and existing satellite E2E acceptance; expect PASS or documented external-service skips only.**
- [ ] **Step 5: Commit** `feat(eo): audit national satellite coverage`.

