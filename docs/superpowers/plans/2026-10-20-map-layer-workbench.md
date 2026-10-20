# Map Layer Workbench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the compressed monolithic map UI with a calm, responsive Kazakhstan workbench driven by real layer and forecast capabilities.

**Architecture:** Keep Leaflet and the current palette, but split state, rendering, controls, timeline, and inspection into focused modules. The backend catalogue is the source of layer availability; pure reducers/selectors are tested without introducing a second UI state framework.

**Tech Stack:** React 19, TypeScript 6, Vite 8, Leaflet 1.9, Lucide React, ECharts, CSS, Node test runner, Playwright

**Spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Global Constraints

- The page title is exactly `AI-SU`; remove `ENERGY MAP` and long promotional headings.
- Preserve the current warm-neutral/navy/blue/cyan/amber/green colour family.
- Desktop layout: 300–340 px left catalogue, flexible map, 360–420 px contextual inspector, 72–96 px timeline only for time-aware layers.
- Mobile/tablet controls become drawers and must not squeeze the map below a usable area.
- Do not show a layer unless the catalogue supplies a real visual product and availability state.
- Provider/debug `EO`, STAC, S3, raw QGIS, and internal geometry details are not primary map UI.
- Meet keyboard, focus, contrast, 44 px touch target, reduced-motion, and accessible-label requirements.

## Review Focus

- Narrow desktop and browser zoom at 200%: drawers remain reachable and the map retains usable dimensions.
- Selected model changes while current timestamp is outside its run: clamp to the nearest available valid time and announce it.
- A layer becomes unavailable after refresh: disable it, preserve user intent separately, and show the provider reason without a blank overlay.
- Thousands of points and reaches enter the viewport: rendering is decluttered and interaction remains responsive.
- Reduced-motion or hidden tab: wind/timeline animation stops without losing the selected timestamp.

---

### Task 1: Typed map contracts and state reducer

**Files:**
- Create: `frontend/src/features/map/types.ts`
- Create: `frontend/src/features/map/state.ts`
- Create: `frontend/src/features/map/state.test.mjs`
- Modify: `frontend/src/api/map.ts`
- Modify: `frontend/package.json`

**Interfaces:**
- Consumes: national map, hydro, forecast, and satellite API contracts.
- Produces: `LayerDefinition`, `LayerState`, `ForecastCapabilities`, `MapSelection`, `MapWorkbenchState`; `mapWorkbenchReducer(state, action) -> state`; selectors `availableValidTimes`, `activeRenderableLayers`, `effectiveSelectionTime`.

- [ ] **Step 1: Write failing pure-state tests** for catalogue refresh, unavailable layers, mutually exclusive forecast layers, model/run switch, exact timeline clamping, persisted opacity, and reduced-motion animation state.
- [ ] **Step 2: Run** `node --experimental-strip-types --test frontend/src/features/map/state.test.mjs` and expect missing module/types.
- [ ] **Step 3: Implement typed API contracts and reducer** with serialisable state and no React/Leaflet objects.
- [ ] **Step 4: Run the state tests and `npm --prefix frontend run build`; expect PASS.**
- [ ] **Step 5: Commit** `refactor(map): define workbench state contracts`.

### Task 2: Layer catalogue and responsive shell

**Files:**
- Create: `frontend/src/features/map/MapWorkbench.tsx`
- Create: `frontend/src/features/map/LayerCatalogue.tsx`
- Create: `frontend/src/features/map/MapToolbar.tsx`
- Create: `frontend/src/features/map/MapDrawers.tsx`
- Create: `frontend/src/features/map/map-workbench.css`
- Create: `frontend/e2e/map-workbench.spec.ts`
- Modify: `frontend/src/pages/Map.tsx`
- Modify: `frontend/src/pages/Map.css`

**Interfaces:**
- Consumes: Task 1 reducer/catalogue.
- Produces: `MapWorkbench`, `LayerCatalogue`, `MapToolbar`, and accessible drawer/shell props; `Map.tsx` becomes a route-level data/orchestration component.

- [ ] **Step 1: Add Playwright failing assertions** in `frontend/e2e/map-workbench.spec.ts` for `AI-SU`, desktop panel widths, closed empty inspector, mobile drawers, keyboard navigation, and absence of `ENERGY MAP`/technical EO status.
- [ ] **Step 2: Run the focused Playwright spec** against the current UI and expect failures.
- [ ] **Step 3: Implement the balanced shell and catalogue groups** using semantic buttons/details only where disclosure is appropriate; remove oversized summary cards and internal provider panels.
- [ ] **Step 4: Run build, lint, and focused Playwright tests at desktop, tablet, and mobile viewports; expect PASS.**
- [ ] **Step 5: Commit** `feat(map): introduce balanced layer workbench`.

### Task 3: Kazakhstan-only viewport and feature rendering

**Files:**
- Create: `frontend/src/features/map/KazakhstanMap.tsx`
- Create: `frontend/src/features/map/mapBounds.ts`
- Create: `frontend/src/features/map/mapBounds.test.mjs`
- Create: `frontend/src/features/map/markers.ts`
- Modify: `frontend/src/pages/Map.tsx`

**Interfaces:**
- Consumes: `/map/features`, country/basin boundary APIs, and workbench state.
- Produces: `KAZAKHSTAN_BOUNDS`, `clampViewToKazakhstan(map)`, `featureSymbol(feature, selected)`, and `KazakhstanMap` callbacks `onFeatureSelect`, `onRiverClick`, `onViewportChange`.

- [ ] **Step 1: Write failing bounds/symbol tests** for Kazakhstan fit/maxBounds, outside-country click rejection, category-specific symbols, selected river line emphasis, and representative-point labelling.
- [ ] **Step 2: Run the pure tests** and expect missing modules.
- [ ] **Step 3: Extract Leaflet lifecycle from `Map.tsx`**; add country mask, viewport-bounded fetching, basin/region selection, zoom-aware visibility, decluttering, and physical geometry hit targets.
- [ ] **Step 4: Run pure tests, build, and Playwright assertions that world navigation is constrained and all eight basins can be focused; expect PASS.**
- [ ] **Step 5: Commit** `feat(map): constrain and render Kazakhstan water layers`.

### Task 4: River click and operational inspector

**Files:**
- Create: `frontend/src/features/map/ObjectInspector.tsx`
- Create: `frontend/src/features/map/RiverProfile.tsx`
- Create: `frontend/src/features/map/ObservationChart.tsx`
- Create: `frontend/src/features/map/TopologyPanel.tsx`
- Create: `frontend/src/features/map/inspector.ts`
- Create: `frontend/src/features/map/inspector.test.mjs`
- Modify: `frontend/src/pages/Map.tsx`

**Interfaces:**
- Consumes: river-at, entity profile/network/observations APIs.
- Produces: `buildInspectorSections(selectionBundle) -> InspectorSection[]`; inspector tabs/sections for overview, measurements, topology, forecast, satellite, and provenance.

- [ ] **Step 1: Write failing selector tests** for latest measurement/freshness, station-scoped labels, missing data blockers, upstream/downstream ordering, and water-quality sample metadata.
- [ ] **Step 2: Run the tests** and expect missing inspector selector.
- [ ] **Step 3: Implement line click resolution and inspector**; opening a selection must not recenter unexpectedly, and technical provenance is progressively disclosed.
- [ ] **Step 4: Add Playwright coverage** that clicking two points on the same river resolves the same canonical river when linked, while an unresolved reach shows its blocker; run tests/build and expect PASS.
- [ ] **Step 5: Commit** `feat(map): inspect rivers and connected water evidence`.

### Task 5: Model-aware timeline and forecast layers

**Files:**
- Create: `frontend/src/features/map/ForecastControls.tsx`
- Create: `frontend/src/features/map/ForecastTimeline.tsx`
- Create: `frontend/src/features/map/ForecastLegend.tsx`
- Create: `frontend/src/features/map/ForecastRasterLayer.tsx`
- Create: `frontend/src/features/map/WindParticleLayer.ts`
- Create: `frontend/src/features/map/windParticles.test.mjs`
- Modify: `frontend/src/features/map/KazakhstanMap.tsx`

**Interfaces:**
- Consumes: forecast capability/tile/vector APIs and Task 1 selectors.
- Produces: model/run/variable controls, exact valid-time timeline, raster overlay, legend, and `WindParticleLayer` with `setField`, `setOpacity`, `start`, `stop`, `destroy`.

- [ ] **Step 1: Write failing timeline/wind tests** for GFS/IFS/AIFS/ICON differing leads, gaps, cycle switch clamping, particle interpolation, viewport clipping, reduced motion, and document visibility pause.
- [ ] **Step 2: Run the pure tests** and expect missing components/layer.
- [ ] **Step 3: Implement capability-driven controls and renderers**; prefetch only adjacent valid times, cancel stale requests, and expose loading/error/stale states.
- [ ] **Step 4: Add Playwright assertions** for differing model limits, timestamp playback, opacity/legend, wind pause, and no lightning icon for CAPE-only data; run build/lint/tests and expect PASS.
- [ ] **Step 5: Commit** `feat(map): add model-aware forecast timeline`.

### Task 6: Weather semantics and alert styling

**Files:**
- Create: `frontend/src/features/map/weatherStyle.ts`
- Create: `frontend/src/features/map/weatherStyle.test.mjs`
- Create: `frontend/src/features/map/WeatherSymbols.tsx`
- Modify: `frontend/src/features/map/ForecastRasterLayer.tsx`
- Modify: `frontend/src/features/map/ForecastLegend.tsx`

**Interfaces:**
- Consumes: variable metadata and grid/point values.
- Produces: `styleWeatherValue(variable, value, metadata) -> WeatherStyle`, `weatherSymbols(frame) -> WeatherSymbol[]`, including explicitly derived cyclone-candidate polygons.

- [ ] **Step 1: Write failing semantic tests** for dark cloud thresholds, precipitation intensity, temperature/soil legends, explicit lightning, CAPE-only wording, derived cyclone-candidate wording, missing/nodata, and unit-aware thresholds.
- [ ] **Step 2: Run the test** and expect missing style module.
- [ ] **Step 3: Implement palette scales and sparse symbols** consistent with current colours; do not add decorative storms where the data does not support them.
- [ ] **Step 4: Run pure tests, visual Playwright snapshots for representative states, and accessibility checks; expect PASS.**
- [ ] **Step 5: Commit** `feat(map): render evidence-based weather semantics`.

### Task 7: Frontend regression and performance gate

**Files:**
- Modify: `frontend/e2e/map-workbench.spec.ts`
- Create: `frontend/e2e/map-performance.spec.ts`
- Modify: `frontend/README.md`
- Modify: `frontend/package.json`

**Interfaces:**
- Consumes: Tasks 1–6.
- Produces: `test:map`, `test:e2e:map`, and reproducible mocked map API fixtures.

- [ ] **Step 1: Add failing regression cases** for 10k reaches, 2k points, repeated layer toggles, aborted requests, empty/degraded APIs, 200% zoom, keyboard-only selection, and no animation under reduced motion.
- [ ] **Step 2: Run the new suite** and record the current failures/performance baseline.
- [ ] **Step 3: Add only measured optimisations** such as memoised selectors, viewport filtering, canvas paths, request cancellation, and renderer cleanup.
- [ ] **Step 4: Run `npm --prefix frontend run lint`, `npm --prefix frontend run build`, map unit tests, and Playwright map suites; expect all PASS with declared interaction/render budgets.**
- [ ] **Step 5: Commit** `test(map): gate accessibility and map performance`.

