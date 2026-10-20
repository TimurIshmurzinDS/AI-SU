# AI-SU Kazakhstan Water Intelligence Platform — Design Specification

**Date:** 2026-10-20  
**Status:** implementation-ready  
**Product name in the interface:** `AI-SU`

## 1. Outcome

AI-SU becomes a nationwide operational map for Kazakhstan's water resources. A hydrologist, Ministry analyst, dispatcher, or HPP representative can open one workspace, select a basin or region, inspect a river at any visible segment, follow upstream/downstream relations, compare observations with satellite products, and animate weather forecasts without writing code.

The release is portable: a clean supported host can clone or unpack the repository, provide its private environment/snapshot bundle, run one bootstrap command, and receive a health-checked application with persistent data.

## 2. Product principles

- Evidence before decoration: a visual layer exists only when it has a real data product, timestamp, units, provenance, and availability state.
- No invented completeness: reference geometry, canonical identity, observations, forecasts, and derived products are different contracts.
- Kazakhstan first: the viewport, search, boundaries, basins, defaults, and coverage reporting are limited to Kazakhstan.
- Progressive disclosure: the default map is calm; analysts can open advanced model, provenance, quality, and topology controls when needed.
- Operational language: provider/debug terms such as `EO`, `STAC`, bucket keys, and raw QGIS layer names are not primary map controls.
- Current colour family is retained: warm neutral surfaces, dark blue-green ink, blue/cyan water, amber warning, green verified state.
- Strict but not sterile: moderate density, 8–12 px radii, clear hierarchy, generous map area, and no excessive pills, gradients, glass effects, or oversized marketing copy.

## 3. Users and core jobs

### Ministry and basin inspectorate analyst

- See national and basin coverage at a glance.
- Filter by all eight water-management basins and administrative regions.
- Inspect current/historical level, discharge, water quality, reservoirs, withdrawals where source-backed, and data freshness.
- Export the visible/selected evidence with provenance.

### Hydrologist

- Click any rendered river segment and resolve it to a reference reach and, where proven, a canonical river.
- Inspect gauges and observations associated with that river, not merely the nearest point.
- Follow tributary, inflow, outflow, reservoir, HPP, and downstream relations.
- Compare observed values, satellite products, and model forecasts on one time axis.

### HPP representative or dispatcher

- See upstream reservoirs/gauges, the river path through the facility, downstream assets, and available inflow/release/generation evidence.
- Understand when a relation is direct, computed, inferred, or unavailable.
- Compare weather and hydrological risk windows without treating a forecast as an observation.

## 4. National spatial scope

The application recognises these eight basin administrations as first-class entities:

1. Aral–Syr Darya (`ARAL_SYRDARYA`)
2. Balkhash–Alakol (`BALKHASH_ALAKOL`; includes the Ili–Balkhash product alias)
3. Irtysh (`IRTYSH`)
4. Ishim (`ISHIM`)
5. Nura–Sarysu (`NURA_SARYSU`)
6. Tobol–Torgai (`TOBOL_TORGAI`)
7. Zhaiyk–Caspian (`ZHAYIK_CASPIAN`; aliases include Ural–Caspian/Урало-Каспийский)
8. Shu–Talas (`SHU_TALAS`)

All current regions and cities of republican significance are valid administrative filters. Basin polygons and administrative boundaries carry a source asset ID, checksum, source version, and validation status. The primary basin source is the Ministry's 23 July 2024 order No. 1-OD, whose appendices describe the eight inspection boundaries and provide turning-point coordinates where applicable: <https://www.gov.kz/org/maidd/documents/details/744463>. A reviewed GeoJSON derived from those descriptions is labelled `OFFICIAL_TEXT_DERIVED_GEOMETRY`; HydroBASINS is never silently substituted for the official management boundary. Country/region boundaries use a versioned public NSDI (`map.gov.kz`) export when its redistribution metadata permits it, otherwise an explicitly supplied local export. Cross-border rivers remain visible within the Kazakhstan viewport; topology may point to an external upstream/downstream entity, but the map does not pan to a world view.

The Leaflet map uses a Kazakhstan maximum bound, Kazakhstan initial fit, bounded search results, and a dimmed outside-country mask. Basemap tiles are context only and are never counted as platform data.

## 5. Data truth model

### 5.1 Four spatial contracts

1. `REFERENCE_FEATURE`: source-backed river reach, waterbody polygon, basin, or administrative boundary; selectable and searchable, but not automatically a canonical object.
2. `CANONICAL_ENTITY`: one resolved physical/administrative object with aliases and evidence.
3. `SPATIAL_REPRESENTATION`: a versioned point/line/polygon attached to a canonical entity with role and validation state.
4. `MAP_PRODUCT`: a time-bound rendered product such as precipitation, forecast wind, NDWI water mask, cloud cover, or anomaly.

The UI never substitutes a representative point for a physical river line and never reports basin geometry as waterbody geometry.

### 5.2 River selection contract

`GET /api/analytics/hydro/river-at?lat={lat}&lon={lon}&max_distance_m={m}` returns:

- the clicked source reach and distance;
- canonical river identity when an evidence-backed link exists;
- basin and administrative membership;
- immediate upstream/downstream reach IDs;
- connected stations, reservoirs, HPPs, and waterbodies with relation evidence;
- available observation parameters, latest timestamp, and freshness;
- explicit blockers for unresolved identity, missing time series, or unknown topology.

Clicking a line does not manufacture river-wide values. A gauge observation is labelled with its station and its proven river relation. Water composition is shown only for source-backed sampling points/areas and includes sample date, parameter, unit, method/quality where available.

### 5.3 Knowledge graph

First-class classes add `WaterManagementBasin`, `RiverReach`, `Catchment`, `ForecastModel`, `ForecastRun`, and `SatelliteProduct`. Relations add `withinBasin`, `upstreamOf`, `downstreamOf`, `monitors`, `inflowTo`, `outflowFrom`, and `generatedFor`. Existing `flowsInto`, `tributaryOf`, `drainsTo`, `locatedOn`, and `usesReservoir` remain supported.

Every operational relation exposes evidence type (`DIRECT`, `COMPUTED`, `INFERRED`), provenance, and temporal validity. A visual flow path uses physical river geometry where available; a straight semantic connector is visually distinct and never described as infrastructure.

## 6. Source and acquisition policy

- WeatherX/WeatherEx/Windy-like products are interaction references only. Their proprietary data, tiles, or private endpoints are not scraped or redistributed.
- Forecast data comes from registered official/public model distribution channels and records licence/redistribution constraints per source.
- NOAA GFS, ECMWF Open Data, and DWD ICON adapters are separate and idempotent. Each adapter lists available runs/files before download and supports bounded spatial/variable acquisition.
- Kazhydromet and data.egov connectors become Kazakhstan-wide where the public source contract permits it.
- NISVR/qazsu remains local-export-only. No login automation, private API reverse engineering, or bypass is added.
- HydroSHEDS/HydroRIVERS/HydroBASINS/HydroLAKES processing uses a Kazakhstan polygon or basin ID set, not the current Ili–Balkhash bounding box.
- Ministry order No. 1-OD boundary text/coordinates and NSDI boundary exports are registered immutable sources; manual digitisation is dual-reviewed and its derivation method is published.
- Every raw asset remains immutable and checksum-addressed; parsed facts retain a record locator.

## 7. Forecast capability model

The client never hard-codes one universal timeline. It asks `GET /api/weather/capabilities`, selects a model/run/variable, then uses the returned valid times.

Baseline registry defaults, verified against official model documentation:

| Model | Cycles | Baseline maximum lead | Time-step rule |
|---|---|---:|---|
| NOAA GFS 0.25° | 00/06/12/18 UTC | 384 h | 1 h through +120 h, then 3 h |
| ECMWF IFS Open | 00/12 UTC | 360 h | 3 h through +144 h, then 6 h (Cycle 50r1 current contract) |
| ECMWF IFS Open short cycles | 06/18 UTC | 144 h | 3 h (Cycle 50r1 current contract) |
| ECMWF AIFS Single | 00/06/12/18 UTC | 360 h | 6 h |
| DWD ICON Global | 00/12 UTC: 180 h; 06/18 UTC: 120 h | adapter index is authoritative | source-published lead times |

Official references:

- GFS: <https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php>
- GFS products: <https://www.nco.ncep.noaa.gov/pmb/products/gfs/>
- ECMWF Open Data: <https://www.ecmwf.int/en/forecasts/datasets/open-data>
- ECMWF Open Data streams: <https://confluence.ecmwf.int/pages/viewpage.action?pageId=663003971>
- DWD ICON database: <https://www.dwd.de/DWD/forschung/nwv/fepub/icon_database_main.pdf>

The adapter's discovered run manifest overrides baseline defaults. A run can be partial, delayed, or retired. The capability response includes `run_time`, `available_from`, `available_to`, exact `lead_hours`, variables, levels, spatial resolution, freshness, and gaps. The timeline disables unavailable moments rather than interpolating or pretending they exist.

Initial map variables:

- 10 m wind speed/direction and supported pressure-level wind;
- precipitation rate/accumulation;
- 2 m air temperature;
- soil temperature at source-supported depth levels;
- total/low/mid/high cloud cover;
- mean sea-level pressure;
- computed cyclone-candidate zones from declared pressure-minimum/wind-vorticity rules, always labelled as a derived model diagnostic;
- relative humidity;
- snow depth/accumulation where available;
- CAPE/convective risk;
- explicit lightning/thunder fields only when the selected source supplies them.

Dark cloud styling is driven by cloud/precipitation values. Lightning icons appear only for explicit lightning/thunder data; CAPE alone is labelled `convective potential`, not observed lightning. Cyclone zones are computed from a versioned algorithm over model pressure/wind fields and never presented as an observed or officially named cyclone. Wind particles are animated from real U/V components and pause when the tab is hidden or reduced-motion is requested.

Gridded arrays live as versioned COG/GRIB-derived artifacts in object/file storage. PostgreSQL stores run, variable, extent, valid-time, statistics, artifact URI, checksum, and provenance—not every grid cell. Map tiles are generated/cached from those artifacts.

## 8. Layer system

The layer catalogue is backend-driven. Every `LayerDefinition` has:

- stable ID, group, title, description, legend, units, source attribution;
- rendering kind (`vector`, `raster_tile`, `wms`, `wind_particles`, `symbols`);
- availability and reason when unavailable;
- time/model/run dependencies;
- opacity range, default visibility, mutually exclusive group if applicable;
- quality/provenance link.

Groups:

1. Water resources — rivers, lakes, reservoirs, gauges, HPPs, canals/structures when sourced.
2. Boundaries — country, regions, eight basins, catchments.
3. Observations — level, discharge, water quality, storage/inflow/release.
4. Forecast — wind, precipitation, temperature, clouds, pressure, humidity, soil, snow, convection/lightning.
5. Satellite products — water mask/area, change/anomaly, scene/cloud coverage.
6. Relations — physical topology and evidence connectors.

`EO status` and provider health are removed from the map layer list. Operator diagnostics live in Settings/System status. On the map, users see only `Satellite products`, their dates, quality, and actionable unavailability reasons.

## 9. Map interaction and visual layout

The page header contains only the product title `AI-SU` plus compact workspace context. The balanced desktop layout uses:

- a 300–340 px collapsible left catalogue;
- the map as the dominant flexible surface;
- a 360–420 px contextual right inspector, closed when nothing is selected;
- a 72–96 px bottom timeline only for time-aware layers;
- a compact top row for basin/region/search and active alerts.

Mobile/tablet uses drawers instead of permanently squeezing the map. Keyboard navigation, visible focus, semantic buttons, minimum 44 px touch targets, contrast, `prefers-reduced-motion`, and screen-reader labels are release requirements.

Markers use category-specific symbols and clustering/decluttering. Rivers, polygons, direction arrows, wind particles, station markers, and HPP/reservoir nodes have separate visual grammars. Selection uses line/polygon emphasis plus a contextual inspector—not a larger generic circle.

The inspector prioritises:

1. name, type, basin/region, freshness and quality;
2. current/latest verified measurements;
3. a small time-series view and parameter selector;
4. upstream/downstream assets and river path;
5. forecast at the location/segment;
6. satellite products;
7. provenance and technical details.

## 10. API and storage boundaries

New public read contracts:

- `GET /api/analytics/map/catalog`
- `GET /api/analytics/map/features?bbox=&zoom=&categories=&basin_id=&region_id=`
- `GET /api/gis/qgis/kazakhstan-boundary`, `/api/gis/qgis/regions`, and `/api/gis/qgis/basins`
- `GET /api/analytics/hydro/river-at`
- `GET /api/analytics/hydro/entities/{entity_id}/profile`
- `GET /api/analytics/hydro/entities/{entity_id}/network`
- `GET /api/analytics/hydro/entities/{entity_id}/observations`
- `GET /api/weather/capabilities`
- `GET /api/weather/tiles/{run_id}/{variable_id}/{valid_time}/{z}/{x}/{y}.png`
- `GET /api/weather/vectors/{run_id}/{variable_id}/{valid_time}` for bounded wind grids
- existing EO artifact reads, exposed through the satellite product catalogue.

Large feature collections are viewport/zoom filtered. Country/basin boundaries and stable catalogues use ETags/cache headers. Responses include `generated_at`, source freshness, and partial/degraded flags.

## 11. Portable container release

The supported core path is one command after configuration:

```text
docker compose --profile core up --build -d
```

A wrapper (`scripts/up.ps1` and `scripts/up.sh`) validates `.env`, creates required volumes/networks, detects an optional private snapshot and GraphDB licence, starts the correct profiles, runs migrations/bootstrap idempotently, and waits for readiness. `full` adds GraphDB and QGIS when their licensed/private prerequisites exist. Missing optional services produce a clear degraded state; missing core configuration fails before containers mutate data.

Release requirements:

- multi-stage pinned application image builds the React SPA and runs FastAPI as a non-root user;
- Compose includes application, app DB, DWH, snapshot bootstrap/migrations, and optional GraphDB/QGIS profiles;
- named volumes persist application DB, DWH, GraphDB, tile cache, and artifacts;
- no secret or private dataset is copied into an image;
- `.env.container.example` documents required/optional settings;
- health checks use `/api/health` and `/api/ready`; full readiness reports app DB, DWH, graph, GIS, forecast catalogue, and artifact store separately;
- snapshot restore is checksum-verified, versioned, idempotent, and never overwrites non-empty volumes without an explicit restore command;
- a smoke test builds from a clean checkout, starts core, waits, checks the SPA/API/catalogue, restarts, and verifies persistence;
- Windows Docker Desktop and Ubuntu Docker Engine/Compose v2 are supported.

## 12. Delivery slices and acceptance

### Slice A — national water core

- Eight basin entities and boundaries are queryable.
- Kazakhstan-wide reference hydrography replaces the exact-basin-only view.
- Parser scope is country/basin driven, not hard-coded to Almaty/Jetisu/partial Jambyl.
- Coverage report distinguishes source features, canonical objects, linked observations, and unresolved records.

### Slice B — river intelligence and graph

- Clicking a rendered reach returns a stable reach result anywhere along the line.
- Proven canonical river, gauges, parameters, observations, upstream/downstream relations, reservoirs, and HPPs appear together.
- Unknown identity/data returns a precise blocker, not an empty confident card.

### Slice C — forecast platform

- At least one real official model completes manifest → bounded acquisition → artifact → capability API → tile on map.
- GFS/IFS/AIFS/ICON timelines use their actual run manifests and never share an invented fixed horizon.
- Wind particles, precipitation/cloud styling, 2 m temperature, soil temperature, and convection/lightning semantics obey the selected product.

### Slice D — map workbench and satellite products

- New catalogue, balanced layout, responsive drawers, timeline, legends, opacity, and selection inspector replace the monolithic technical UI.
- The map is constrained to Kazakhstan and has no primary world navigation.
- Provider/debug `EO` controls are absent from the map; real satellite artifacts remain usable.

### Slice E — portable release

- A clean-machine smoke test proves one-command core startup and persistent restart.
- Optional full profile reports exact blockers when GraphDB licence, QGIS assets, external forecast access, or private snapshot is unavailable.
- README contains a short first-run path and recovery/upgrade notes.

## 13. Explicit non-goals for this release

- Claiming complete real-time coverage where no public/authorised feed exists.
- Predicting floods as a certified warning service. The release prepares forecast/observation/topology inputs and labels experimental risk products accordingly.
- Scraping commercial weather products or protected state systems.
- Treating model output, satellite classification, statistical association, or AI text as an authoritative observation.
- Shipping private credentials, restricted raw data, or GraphDB licences inside Git or container images.

