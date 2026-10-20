# National Hydrography and River Intelligence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Ili–Balkhash-only water core with evidence-backed nationwide basin, hydrography, topology, observation, and river-selection services for Kazakhstan.

**Architecture:** Generalise the existing scope and HydroSHEDS publication pipeline instead of creating a parallel parser. Store individual reference reaches and their canonical links in the DWH, project supported relations to the KG, and expose viewport-bounded APIs plus a nearest-reach selection endpoint.

**Tech Stack:** Python 3.11/3.12, pytest, PostgreSQL 16, SQLAlchemy, Shapely/Pyogrio, FastAPI, GraphDB/RDF, GeoJSON

**Spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Global Constraints

- Product name in the interface is exactly `AI-SU`.
- Scope includes the eight basin IDs defined in the spec and only Kazakhstan-facing application geometry; Zhaiyk–Caspian uses `ZHAYIK_CASPIAN` with Ural/Жайық aliases.
- `REFERENCE_FEATURE`, `CANONICAL_ENTITY`, `SPATIAL_REPRESENTATION`, and `MAP_PRODUCT` remain distinct contracts.
- No representative point may be presented as physical river geometry.
- NISVR/qazsu remains `LOCAL_EXPORT_ONLY`; no access automation is permitted.
- Missing identity, topology, or observations return explicit blockers; they are never inferred from proximity alone.
- All source assets and published relations retain checksums, locators, evidence type, and temporal validity.

## Review Focus

- A border-crossing river reach intersects Kazakhstan but its representative point falls outside: include the clipped Kazakhstan geometry and preserve the original source ID.
- Two same-name rivers occur in different basins: keep separate canonical candidates unless source IDs/topology prove identity.
- A click is close to two parallel reaches: use actual geodesic distance, return deterministic tie-break metadata, and never guess a canonical river.
- A river has observations only through an indirectly related gauge: label the station relation and do not call the value river-wide.
- A source refresh removes/renumbers reaches: publish a versioned replacement and retain lineage rather than silently rewriting stable IDs.

---

### Task 1: Kazakhstan scope and basin registry

**Files:**
- Create: `AI-For-Energy-parser/config/kazakhstan_hydro_scope.json`
- Modify: `AI-For-Energy-parser/src/scope/hydro_scope.py`
- Modify: `AI-For-Energy-parser/src/sources/registry.json`
- Test: `AI-For-Energy-parser/tests/test_kazakhstan_hydro_scope.py`

**Interfaces:**
- Consumes: current `load_scope_config()`, `is_target_hydropower_row()`, and entity metadata conventions.
- Produces: `BASIN_IDS: frozenset[str]`, `load_scope_config(path) -> dict`, `is_kazakhstan_hydropower_row(row, *, config=None) -> bool`, and `entity_scope_memberships(entity, *, related_regions=None, related_basins=None) -> set[str]`.

- [ ] **Step 1: Write failing scope tests** asserting all eight IDs load, every Kazakhstan hydropower row is admitted independent of the old three-region rule, non-Kazakhstan rows are rejected, and duplicate river names in different basin memberships remain distinct.
- [ ] **Step 2: Run the tests to verify failure** with `AI-For-Energy-parser/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider AI-For-Energy-parser/tests/test_kazakhstan_hydro_scope.py` and expect missing registry/functions.
- [ ] **Step 3: Generalise `hydro_scope.py` and the source registry** while retaining compatibility wrappers for callers of `is_target_hydropower_row()` and `entity_is_in_geographic_scope()`; add `mwri_basin_boundaries_1_od` and `nsdi_kazakhstan_boundaries`, then replace hard-coded regional inclusion with country and configured basin membership.
- [ ] **Step 4: Run scope and existing regression tests** with `AI-For-Energy-parser/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider AI-For-Energy-parser/tests/test_kazakhstan_hydro_scope.py AI-For-Energy-parser/tests/test_v14_5m_hydro_scope.py AI-For-Energy-parser/tests/test_v14_5n_ili_balkhash_scope.py` and expect PASS.
- [ ] **Step 5: Commit** `feat(parser): generalize water scope to Kazakhstan`.

### Task 2: Country and eight-basin spatial publication

**Files:**
- Create: `AI-For-Energy-parser/src/hydrography/kazakhstan.py`
- Create: `AI-For-Energy-parser/src/sources/connectors/official_basin_boundaries.py`
- Modify: `AI-For-Energy-parser/src/hydrography/hydrosheds_ingest.py`
- Modify: `AI-For-Energy-parser/src/hydrography/hydrolakes.py`
- Test: `AI-For-Energy-parser/tests/test_kazakhstan_hydrography.py`
- Test fixture: `AI-For-Energy-parser/tests/fixtures/kazakhstan_hydrography.geojson`

**Interfaces:**
- Consumes: immutable HydroRIVERS/HydroBASINS/HydroLAKES assets and validated country/basin boundary assets.
- Produces: dataclass `BoundaryPublication`; `parse_official_basin_boundaries(asset) -> BoundaryPublication`, `extract_country_subset(asset_id, *, boundary_path, output_root=None) -> dict`, `assign_basin_membership(geometry, basins) -> list[dict]`, and `build_reach_adjacency(features) -> list[dict]`.

- [ ] **Step 1: Write failing spatial tests** for all eight No. 1-OD boundary identities/aliases, reviewed turning-point conversion, clipped border reaches, eight-basin assignment, invalid geometry repair accounting, stable source IDs, and deterministic upstream/downstream edges.
- [ ] **Step 2: Run the tests to verify failure** and expect missing `kazakhstan` module/functions.
- [ ] **Step 3: Implement official-boundary publication, country clipping, region publication, and basin assignment** using the registered No. 1-OD and NSDI/local-export assets; label text-derived geometry, require review status, and retain ranked memberships for ambiguous intersections.
- [ ] **Step 4: Run** `AI-For-Energy-parser/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider AI-For-Energy-parser/tests/test_kazakhstan_hydrography.py AI-For-Energy-parser/tests/test_hydrosheds_ingest_wave1.py AI-For-Energy-parser/tests/test_basin_geometry.py` and expect PASS.
- [ ] **Step 5: Commit** `feat(parser): publish Kazakhstan hydrography subsets`.

### Task 3: DWH reach, basin, and link model

**Files:**
- Create: `AI-For-Energy-parser/src/dwh/hydrography.py`
- Modify: `AI-For-Energy-parser/src/dwh/schema.py`
- Modify: `AI-For-Energy-parser/src/dwh/temporal_views.py`
- Modify: `AI-For-Energy-parser/src/dwh/loader.py`
- Test: `AI-For-Energy-parser/tests/test_dwh_kazakhstan_hydrography.py`

**Interfaces:**
- Consumes: Task 2 reach/basin manifests and existing canonical entity IDs.
- Produces: `dim_water_basin`, `dim_hydro_reference_feature`, `bridge_hydro_feature_basin`, `bridge_hydro_feature_entity`, `fact_hydro_reach_edge`; `load_hydrography_publication(publication, config=None) -> dict[str, int]`; views `vw_kz_reference_hydrography` and `vw_kz_hydro_entity_coverage`.

- [ ] **Step 1: Write failing DWH tests** for idempotent loading, source-version lineage, unresolved reach preservation, same-name cross-basin separation, and replacement of the old basin-only view without dropping it during migration.
- [ ] **Step 2: Run the focused test** and expect missing schema objects/loader.
- [ ] **Step 3: Add additive schema and loader code**; keep geometry source JSON unchanged, add indexes for basin/type/source ID, and expose only validated active publications through the views.
- [ ] **Step 4: Run DWH tests** with the focused test plus `test_dwh_loader_scope_fallback.py` and `test_dwh_ids.py`; expect PASS and identical second-load counts.
- [ ] **Step 5: Commit** `feat(dwh): store national basin and reach topology`.

### Task 4: Nationwide hydrological knowledge graph

**Files:**
- Modify: `AI-For-Energy-parser/src/graph/vocab.py`
- Modify: `AI-For-Energy-parser/src/graph/ontology_schema.py`
- Modify: `AI-For-Energy-parser/src/scope/hydro_topology.py`
- Create: `AI-For-Energy-parser/src/graph/hydro_topology_projection.py`
- Test: `AI-For-Energy-parser/tests/test_kazakhstan_hydro_topology.py`

**Interfaces:**
- Consumes: Task 3 DWH reach/basin/link rows and existing canonical relations.
- Produces: classes `WaterManagementBasin`, `RiverReach`, `Catchment`; predicates `withinBasin`, `upstreamOf`, `downstreamOf`, `monitors`, `inflowTo`, `outflowFrom`; `project_hydro_topology(rows, *, store=None) -> dict[str, int]`.

- [ ] **Step 1: Write failing ontology/projection tests** that pin domain/range, inverse relations, direct/computed evidence, temporal validity, provenance, and rejection of proximity-only identity links.
- [ ] **Step 2: Run the focused test** and expect missing vocabulary/projection.
- [ ] **Step 3: Implement additive vocabulary and projection**; generalise old region-filtered topology enrichment to country scope and keep inferred closure distinguishable from direct evidence.
- [ ] **Step 4: Run graph tests** including `test_hydrography_sources_and_ontology.py`, `test_v14_5q_ili_balkhash_hydrography.py`, and `test_graph_ntriples.py`; expect PASS.
- [ ] **Step 5: Commit** `feat(graph): project Kazakhstan water topology`.

### Task 5: Viewport map catalogue and river-at-point service

**Files:**
- Create: `backend/analytics/hydro_service.py`
- Create: `backend/analytics/test_hydro_service.py`
- Modify: `backend/analytics/map_service.py`
- Modify: `backend/analytics/routes.py`
- Modify: `frontend/src/api/map.ts`
- Test: `backend/analytics/test_map_selection_contract.py`

**Interfaces:**
- Consumes: Task 3 views and Task 4 graph relations.
- Produces: `map_catalog() -> dict`, `map_features(*, bbox, zoom, categories, basin_id, region_id, limit) -> dict`, `river_at_point(lat, lon, max_distance_m=1500) -> dict`, `hydro_entity_profile(entity_id) -> dict`, `hydro_entity_network(entity_id) -> dict`, and `hydro_entity_observations(entity_id, parameter=None, start=None, end=None) -> dict`.

- [ ] **Step 1: Write failing service/API tests** for bbox filtering, maximum limits, geodesic nearest-reach choice, deterministic ties, unresolved identity blockers, indirect gauge labelling, and invalid/outside-Kazakhstan coordinates.
- [ ] **Step 2: Run** `python -m pytest -q -p no:cacheprovider backend/analytics/test_hydro_service.py backend/analytics/test_map_selection_contract.py` and expect new-contract failures.
- [ ] **Step 3: Implement bounded queries and cached spatial index**; keep individual reach properties for hit-testing, use source geometry for distance, and return partial/degraded metadata when DWH or graph detail is unavailable.
- [ ] **Step 4: Add typed frontend request/response interfaces** and run the same backend tests plus `npm --prefix frontend run build`; expect PASS.
- [ ] **Step 5: Commit** `feat(api): add river intelligence map contracts`.

### Task 6: National, regional, and eight-basin GIS endpoints

**Files:**
- Create: `backend/gis/basin_boundaries.py`
- Create: `backend/gis/administrative_boundaries.py`
- Modify: `backend/gis/routes.py`
- Modify: `backend/gis/basin_boundary.py`
- Create: `backend/gis/test_basin_boundaries.py`
- Modify: `scripts/export_basin_boundary.py`

**Interfaces:**
- Consumes: validated boundary publication produced by Task 2.
- Produces: `basin_boundaries_feature_collection() -> dict`, `kazakhstan_boundary_feature_collection() -> dict`, `region_boundaries_feature_collection() -> dict`; routes `/api/gis/qgis/basins`, `/api/gis/qgis/regions`, and `/api/gis/qgis/kazakhstan-boundary`; the old `/basin-boundary` route remains a compatibility alias for Balkhash–Alakol.

- [ ] **Step 1: Write failing endpoint tests** for eight stable basin IDs, current region IDs, valid WGS84 polygons, country bounds, No. 1-OD/NSDI provenance, text-derived geometry labels, and missing/invalid asset 503 behavior.
- [ ] **Step 2: Run the GIS tests** and expect missing module/routes.
- [ ] **Step 3: Implement the boundary reader and routes** with mtime/size cache invalidation and no trust in unvalidated shapefile labels.
- [ ] **Step 4: Run** `python -m pytest -q -p no:cacheprovider backend/gis/test_basin_boundaries.py backend/gis/test_basin_boundary.py backend/gis/test_qgis_service.py tests/test_export_basin_boundary.py` and expect PASS.
- [ ] **Step 5: Commit** `feat(gis): expose Kazakhstan and eight basin boundaries`.

### Task 7: National parser CLI and coverage gate

**Files:**
- Create: `AI-For-Energy-parser/src/cli_kazakhstan_water.py`
- Modify: `AI-For-Energy-parser/src/cli.py`
- Create: `AI-For-Energy-parser/src/audit/kazakhstan_water_coverage.py`
- Test: `AI-For-Energy-parser/tests/test_kazakhstan_water_coverage.py`
- Modify: `AI-For-Energy-parser/README.md`

**Interfaces:**
- Consumes: Tasks 1–6 publication functions.
- Produces: CLI commands `kz-water-build`, `kz-water-publish`, `kz-water-audit`; `build_coverage_report(...) -> dict` separating reference features, canonical entities, observation-linked objects, topology-linked objects, and unresolved records.

- [ ] **Step 1: Write failing audit tests** for all eight basins, empty-source behaviour, unresolved record accounting, and nonzero values never being fabricated from missing categories.
- [ ] **Step 2: Run the focused test** and expect missing audit/CLI.
- [ ] **Step 3: Implement orchestration and dry-run defaults**; mutation requires explicit `--apply`, and publication prints snapshot/checksum IDs.
- [ ] **Step 4: Run the parser suite relevant to scope/hydrography/DWH/graph plus `python -m compileall -q AI-For-Energy-parser/src`; expect PASS.**
- [ ] **Step 5: Commit** `feat(parser): add national water publication workflow`.

