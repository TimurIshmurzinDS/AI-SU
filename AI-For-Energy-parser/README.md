# AI-For-Energy Parser

Data ingestion, normalization, provenance, canonicalization, and publication pipeline for [AI-For-Energy](../README.md).

The parser turns registered source assets into validated basin-scoped data products for PostgreSQL DWH, GraphDB, the spatial registry, and downstream application snapshots. It is the data-engineering layer; an LLM is never treated as an authoritative parser of facts.

## Pipeline

```text
Source Registry
      ↓
acquisition or authorized local import
      ↓
immutable Raw / Bronze asset + checksum
      ↓
structured parsing / table extraction / bounded OCR
      ↓
normalization and source-specific semantics
      ↓
validation, deduplication and entity resolution
      ↓
scope classification and canonical entities
      ├── PostgreSQL DWH
      ├── GraphDB semantic + provenance graphs
      ├── spatial registry / QGIS publication
      └── source and evidence layers
```

Core guarantees are immutable Bronze assets, provenance from published facts back to source records, validation before projection, idempotent reruns, and no invented geometry or missing values.

## Source registry and provenance

The Source Registry records source identity, category, acquisition policy, status, and processing state. Every acquired document or file becomes a `SourceAsset` with its URL or authorized local path, checksum, publication/load metadata, and source ID. Record/evidence locators connect normalized facts and canonical entities back to that asset.

Repeated acquisition is deduplicated by stable source identity and checksums. A `READY` source status does not mean every record is in the Ile–Balkhash application layer; scope classification and entity linkage remain separate steps.

Source categories include hydrometeorology, energy and hydropower, government open data, geospatial reference data, and Earth observation catalogues. Counts change as immutable runs are added, so current coverage belongs in generated audit manifests rather than this README.

## Supported inputs

The current code supports registered or manually supplied CSV, XLS/XLSX, JSON/JSONL, GeoJSON and other geospatial vector inputs, HTML/web resources, PDF documents, archives, and source-specific tabular exports. OCR is used only when normal text/table extraction is insufficient and source policy permits it. Use `python -m src.cli --help` and source-specific adapters as the authoritative command inventory.

## Manual and automatic modes

- **Manual:** inspect, ingest, parse, profile, or process an explicitly supplied file/folder. This is also the only permitted path for authorized local exports from excluded automated sources.
- **Automatic:** discover and process registered sources according to their explicit access policy, date bounds, rate limits, and source-specific adapters.

Automatic mode is not a blanket web scraper. A source without an allowed automated acquisition route remains blocked or manual-only.

## Data model

The pipeline separates immutable Raw/Bronze assets, extracted evidence, normalized candidates, validation results, canonical entities and relations, DWH observations, graph assertions, and versioned spatial representations.

Geographic/context scope uses:

- `BASIN_DIRECT`
- `BASIN_ENTITY_LINKED`
- `NATIONAL_CONTEXT`
- `GLOBAL_CONTEXT`
- `OUT_OF_SCOPE`
- `UNRESOLVED_SCOPE`

Only evidence-backed basin entities and application-eligible representations are projected into basin application layers.

## Water-resource facts

When a source explicitly supplies them, adapters can normalize discharge, water level, water-level change, critical level, inflow, outflow/release, surface area, geometry, river/lake/reservoir metadata, water-quality indicators, and temporal coverage.

The parser does not infer:

- volume from surface area;
- depth from geometry;
- turbine discharge from river/gauge discharge;
- a missing observation as zero;
- a complete year from a partial reporting period.

Depth and volume may be represented when source-backed, but they are not universally available.

## Water quality

Water-quality records are validated for parameter semantics, unit, date/reporting period, object identity, basin membership, duplicates, source locator, and parsing confidence before canonical projection. Some sources support only waterbody/reporting-period summaries rather than station-level sampling. Absence of a reported parameter is not a zero measurement.

## Entity resolution

The canonical rule is one physical object, one canonical entity. Name similarity or nearest-neighbour distance alone is insufficient to merge rivers, hydrological stations, HPPs, lakes, or reservoirs. Resolution uses source identifiers, type, aliases, region/basin context, topology, and source-backed relations. Ambiguous candidates remain unresolved with a machine-readable blocker.

## Spatial rules

Spatial representations have explicit roles:

- river physical geometry: `LineString` or `MultiLineString`;
- lake/reservoir physical geometry: source-backed polygonal geometry;
- station/HPP observation or facility location: source-backed point;
- EO analysis zone: bounded computational AOI;
- representative point: optional display/identity reference.

A representative point is not a physical river line. A basin boundary is not object geometry. An EO scene footprint is not a waterbody boundary. Surface area is not volume. Reference-only and out-of-scope geometry must not enter the application layer.

## Provenance example

```json
{
  "source_id": "registered-source",
  "source_asset_id": "immutable-asset-reference",
  "source_checksum": "sha256:...",
  "record_locator": "sheet-or-page-and-row",
  "validation_status": "VALIDATED",
  "scope_status": "BASIN_DIRECT"
}
```

Public examples use descriptive placeholders and never expose credentials or private machine paths.

## Outputs

Publication can be run independently for PostgreSQL DWH numerical/temporal data, GraphDB semantic and provenance graphs, the spatial registry and QGIS/application layers, and source/provenance audit layers. A QGIS refresh is a downstream publication step, not a new source of truth.

## Installation

From the parser directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dwh.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-graph.txt
```

Copy the relevant `.env.*.example` files to local ignored configuration or set environment variables. Never commit the GraphDB license or real database credentials.

Start services:

```powershell
docker compose -f docker-compose.dwh.yml up -d
docker compose -f docker-compose.graphdb.yml up -d
```

Check connectivity before mutation:

```powershell
.\.venv\Scripts\python.exe -m src.cli dwh-doctor
.\.venv\Scripts\python.exe -m src.cli graph-doctor
.\.venv\Scripts\python.exe -m src.cli production-check --strict
```

## CLI

Always use current help output for flags:

```powershell
.\.venv\Scripts\python.exe -m src.cli --help
.\.venv\Scripts\python.exe -m src.cli COMMAND --help
```

Representative staged commands:

```powershell
.\.venv\Scripts\python.exe -m src.cli inspect-file PATH
.\.venv\Scripts\python.exe -m src.cli ingest-file PATH
.\.venv\Scripts\python.exe -m src.cli parse-file PATH
.\.venv\Scripts\python.exe -m src.cli profile-file PATH
.\.venv\Scripts\python.exe -m src.cli inspect-evidence ASSET_ID
.\.venv\Scripts\python.exe -m src.cli build-candidates SOURCE_ID
.\.venv\Scripts\python.exe -m src.cli inspect-candidates SOURCE_ID
.\.venv\Scripts\python.exe -m src.cli validate-source SOURCE_ID
.\.venv\Scripts\python.exe -m src.cli inspect-validated SOURCE_ID
.\.venv\Scripts\python.exe -m src.cli build-canonical SOURCE_ID
.\.venv\Scripts\python.exe -m src.cli inspect-canonical SOURCE_ID
.\.venv\Scripts\python.exe -m src.cli dwh-stats
.\.venv\Scripts\python.exe -m src.cli graph-stats
```

Publication commands such as `dwh-load`, `graph-load`, `web-project`, `production-run`, and `run-full` can modify external state. Review their `--help`, target URLs, scope, and preflight output first. `cleanup-production` is a guarded domain workflow, not a replacement for deleting `storage/` manually.

### Kazakhstan national water workflow

The national workflow covers the eight configured water-management basins and
keeps source reference reaches separate from canonical water entities. Every
command is a dry run unless `--apply` is supplied:

```powershell
.\.venv\Scripts\python.exe -m src.cli kz-water-build --source PATH_TO_REVIEWED_PUBLICATION --output storage/publications/kazakhstan_water/national_snapshot.json
.\.venv\Scripts\python.exe -m src.cli kz-water-build --source PATH_TO_REVIEWED_PUBLICATION --output storage/publications/kazakhstan_water/national_snapshot.json --apply
.\.venv\Scripts\python.exe -m src.cli kz-water-publish --snapshot storage/publications/kazakhstan_water/national_snapshot.json
.\.venv\Scripts\python.exe -m src.cli kz-water-publish --snapshot storage/publications/kazakhstan_water/national_snapshot.json --apply
.\.venv\Scripts\python.exe -m src.cli kz-water-audit --snapshot storage/publications/kazakhstan_water/national_snapshot.json --output storage/audit/kazakhstan_water_coverage.json --apply
```

Build output includes a deterministic snapshot ID and SHA-256 checksum.
Publication is idempotent in the DWH, preserves source-version reach lineage,
and writes separate semantic/provenance N-Triples artifacts. The audit reports
reference, canonical, observation-linked, topology-linked, and unresolved
coverage independently; an absent category is reported as zero and never
fabricated. NISVR/qazsu remains local-export-only.

## Source safety policy

NISVR/qazsu.gov.kz is `EXCLUDED` from automated acquisition. Do not implement crawling, scraping, authentication automation, session/cookie automation, API reverse engineering, or login bypasses. Only manually supplied and authorized local exports may be processed, with normal immutable-asset and provenance controls.

All adapters must respect source access, rate limits, licensing, and redistribution terms. A file that is valid for local research is not automatically valid for a public dataset.

## Testing

```powershell
.\.venv\Scripts\python.exe -m compileall -q src
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .test-tmp
.\.venv\Scripts\python.exe -m src.cli production-check --strict
.\.venv\Scripts\python.exe -m src.cli dwh-doctor
.\.venv\Scripts\python.exe -m src.cli graph-doctor
```

Run integration or `apply/load/init` tests only against intended local services. From the project root, release checks use `python scripts/validate_release.py` after staging has been prepared.

## Storage and operational safety

`storage/`, Bronze/raw assets, evidence, historical exports, and provenance are research data, not disposable build output. Do not use `docker compose down -v`, remove database volumes, prune volumes, or recursively delete `storage/` during normal development. Back up external stores before migrations.

## Limitations

- heterogeneous documents and source-specific semantics require adapter-level validation;
- OCR can be ambiguous and must retain confidence and locators;
- station, HPP, spatial, water-quality, and water-balance coverage remains incomplete;
- some source assets are local-only or redistribution-restricted;
- unresolved geographic scope and entity identity are retained as blockers rather than guessed;
- public-source layout and availability can change independently of the parser.
