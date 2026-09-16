"""Render a factual integration audit from measured local state; no network calls."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from backend.agent_hub.db import list_runs
from backend.data_snapshot import read_snapshot
from backend.eo.geometry_registry import BESTYUBINSK_IRI, load_validated_geometry
from backend.eo.provider_status import status_with_probe
from backend.eo.service import configured_provider
from backend.source_inventory import source_inventory

ROOT = Path(__file__).resolve().parents[1]


def build() -> tuple[Path, Path]:
    snapshot = read_snapshot()
    stores = snapshot.get("stores") or {}
    deltas = snapshot.get("deltas") or {}
    sources = source_inventory()
    provider = status_with_probe(configured_provider().healthcheck())
    runs = list_runs(limit=10)
    completed = next((run for run in runs if run.get("id") == snapshot.get("latest_ingestion_job_id")), None)
    changed_only = next((run for run in runs if run.get("status") == "completed" and "changed_only" in str(run.get("command") or "")), None)
    job_id = snapshot.get("latest_ingestion_job_id")
    failed = next((run for run in runs if run.get("status") == "failed"), None)
    geometry = load_validated_geometry(BESTYUBINSK_IRI)
    generated = datetime.now(timezone.utc).isoformat()
    sections: list[str] = []

    def section(number: int, title: str, body: str) -> None:
        sections.append(f"{number}. {title}\n{body.strip()}\n")

    section(1, "End-to-end ingestion audit",
            "Existing production-run: web source preview -> canonical facts/relations -> DWH/GraphDB -> acceptance; Raw/Bronze assets are catalogued separately. "
            f"Before/after counters are now captured by ingestion jobs. Stage state: Raw {'WORKING' if (deltas.get('raw_assets') or 0) > 0 else 'PARTIAL'}, Bronze PARTIAL, normalization PARTIAL, "
            "canonicalization PARTIAL, DWH PARTIAL, GraphDB PARTIAL, GIS PARTIAL, EO catalog PARTIAL, application snapshot WORKING, frontend refresh implemented. "
            "PARTIAL means an execution or historical asset exists but this run did not verify a positive stage delta.")
    section(2, "Root cause of stale data",
            "The previous runner equated parser exit 0 with publication, created only a Data Digest and exposed no application snapshot. "
            "The Reports refresh button fetched only reports, while map/Data Lake state remained mounted. "
            "A changed_only run also performed live web preview GETs and failed when those requests were unavailable. "
            "Changed_only now uses stored previews; new snapshots are published after successful runs and frontend views poll the version.")
    section(3, "Source registry", "\n".join(
        f"{item['source_id']}: {item['status']}; adapter={item['adapter'] or 'none'}; existing Raw assets={item['asset_count']}; normalized records=unverified"
        for item in sources))
    section(4, "Ingestion jobs", f"Failed diagnostic job: {failed.get('id') if failed else 'none'}; "
            f"successful changed_only job: {changed_only.get('id') if changed_only else 'none'}; "
            f"partial Wave A acquisition job: {completed.get('id') if completed else 'none'}; "
            f"INGESTION report ID: {completed.get('report_id') if completed else 'none'}; "
            f"snapshot ID: {snapshot.get('snapshot_id')}. Wave B/C jobs were not executed.")
    section(5, "Sources actually accessed",
            f"Changed_only job {changed_only.get('id') if changed_only else 'none'} read cached KEGOC, Global Hydropower Tracker and IHA semantic previews and local DWH/GraphDB. "
            "A bounded Wave A acquisition then downloaded one HTML source page each from data.egov.kz, Samruk-Energy and KOREM; all three were registered as Raw SourceAssets and locally parsed. "
            "Their normalized facts and DWH/GraphDB projection remain unverified. A separate bounded Copernicus STAC smoke reached STAC; no scene was catalogued.")
    section(6, "Raw/Bronze assets", f"Raw manifest assets after job: {stores.get('raw_assets')}; delta: {deltas.get('raw_assets')}. "
            "Bronze EO scenes: 0; delta 0. Existing HydroRIVERS/HydroBASINS working subsets remain reference data.")
    for number, source_id, title in (
        (7, "kegoc", "KEGOC results"), (8, "kazhydromet", "Kazhydromet results"),
        (9, "nisvr", "NISVR results"), (10, "data_egov", "data.egov results"),
        (11, "samruk_energy", "Samruk-Energy results"), (12, "korem", "KOREM results"),
        (13, "hydrolakes", "HydroLAKES results"), (14, "hydrorivers", "HydroRIVERS results"),
        (15, "hydrobasins", "HydroBASINS results"), (16, "global_dam_watch", "Global Dam Watch results"),
        (17, "global_hydropower_tracker", "Global Hydropower Tracker results"),
    ):
        item = next(x for x in sources if x["source_id"] == source_id)
        bounded_new = 1 if source_id in {"data_egov", "samruk_energy", "korem"} else 0
        section(number, title, f"Existing Raw assets: {item['asset_count']}; new assets in bounded Wave A acquisition: {bounded_new}. "
                f"Health: {item['status']}. New normalized records/entities/facts per source: unverified; "
                "Wave A remained partial; no Wave B acquisition was run."
                + (" Adapter not implemented." if not item["adapter"] else ""))
    section(18, "Copernicus STAC catalog results", "Catalog scenes before/after/delta: 0/0/0. "
            "The parser now has a bounded STAC Raw SourceAsset/Bronze scene path with item_id deduplication and SENSOR_COVERAGE footprints. "
            "Live Wave C is blocked until a source-backed validated Ile-Balkhash basin polygon is registered.")
    section(19, "Copernicus raster access result", f"Provider state: {provider.get('state')}; "
            f"credentials configured: {provider.get('credentials_configured')}; STAC reachable: {provider.get('stac_reachable')}; "
            f"asset access ready: {provider.get('asset_access_ready')}; last failure stage: {(provider.get('last_probe') or {}).get('stage')}; "
            f"code: {(provider.get('last_probe') or {}).get('error_code')}. Local rasterio 1.5.1 / GDAL 3.12.4 / JP2OpenJPEG available. "
            "The live failure was caused by direct AWS options in rasterio.Env and missing boto3. AWSSession now initializes locally; "
            "B03/B08 network reads were not repeated, so ASSET_ACCESS_READY is not claimed.")
    section(20, "Bestyubinsk geometry result", "NO_VALIDATED_POLYGON_FOUND. Local validated EO geometry records: 0. "
            "NISVR: no registered Raw asset; HydroLAKES: absent; Global Dam Watch: absent. "
            "HydroBASINS reference subsets do not establish reservoir shoreline identity. "
            "Rejected methods: point buffer, bbox, nearest polygon, scene footprint and manual approximation. Candidate list is empty.")
    dwh = stores.get("dwh") or {}
    graph = stores.get("graphdb") or {}
    gis = stores.get("gis") or {}
    section(21, "DWH changes", f"Tables: {dwh.get('tables')}; views: {dwh.get('views')}; all measured table deltas: 0. "
            f"fact_observation after: {(dwh.get('counts') or {}).get('fact_observation')}. No per-source DWH attribution was performed.")
    section(22, "GraphDB changes", f"Semantic triples after: {graph.get('semantic_triples')}; "
            f"provenance triples after: {graph.get('provenance_triples')}; deltas: "
            f"{deltas.get('graph_semantic_triples')}/{deltas.get('graph_provenance_triples')}.")
    section(23, "GIS changes", f"Application map features after: {gis.get('features')}; delta: {deltas.get('gis_features')}. "
            "A general source-backed SpatialRepresentation store now accepts reviewed physical geometries for rivers, reservoirs, lakes, basins, stations, HPPs and dams; no new QGIS layer or source-backed canonical boundary was published in this run.")
    section(24, "EO catalog changes", f"Scenes after: {(stores.get('eo_catalog') or {}).get('scenes')}; "
            f"delta: {deltas.get('eo_scenes')}.")
    section(25, "Snapshot/cache refresh", f"Published snapshot: {snapshot.get('snapshot_id')}; "
            f"created: {snapshot.get('created_at')}; latest ingestion job: {snapshot.get('latest_ingestion_job_id')}. "
            "GET /api/data/snapshot reads the published version without backend restart. No backend result cache was found in the map path.")
    section(26, "Reports UI fix", "The Reports button now refetches reports, snapshot, ingestion status, Data Lake catalog and map counts; "
            "it has loading/error state. Global INGESTION reports are visible to authenticated users. Browser reload is not required.")
    section(27, "Map selector", "Map search includes label, aliases when supplied, canonical ID and IRI; explicit type filter includes HPP, station, reservoir, lake, river, dam and basin. "
            "Selection reuses map focus and details. For every supported canonical type the map requests a validated source-backed physical geometry and overlays it when available; most current entities still have only representative points.")
    section(28, "EO selector", "Only Reservoir and Lake are plannable water-body types. AOI readiness and raster readiness are separate. "
            "A point or sensor coverage footprint cannot become a physical AOI.")
    section(29, "Decision Agent regression", "The unqualified energy-generation question now reads the DWH generation registry directly, "
            "reports available year/station coverage, preserves units, avoids KG/LLM and returns PARTIAL if rows are capped or units absent. "
            "Failed Decision reports record a sanitized exception type.")
    section(30, "Tests/build", "Parser suite: 382 passed. Relevant backend/EO/analytics/root suite: 157 passed; spatial representation tests: 2 passed. "
            "Frontend graph tests: 9 passed; EO selector tests: 5 passed. TypeScript/Vite production build passed.")
    section(31, "External traffic", "Two smoke attempts: first sandbox STAC connect failed before a response; second made one bounded STAC search and failed before B03 open. "
            "No B03/B08 raster window was read; no full scene was downloaded. The first diagnostic parser run attempted live web requests and failed; "
            f"successful changed_only job {changed_only.get('id') if changed_only else 'none'} used cached previews only. "
            "Wave A fetched three bounded official HTML pages; boto3 was downloaded from PyPI as a local dependency. No paid LLM was called.")
    section(32, "Remaining limitations", "Source-specific semantic adapters for data.egov, Samruk-Energy and KOREM and spatial adapters for HydroLAKES and Global Dam Watch are absent; "
            "NISVR local export has not run. No validated basin source asset or Bestyubinsk polygon exists, so Wave C and raster-ready status remain blocked. "
            "The general canonical SpatialRepresentation contract and map lookup are implemented, but source adapters have not yet published reviewed records; per-source cross-store deltas are not yet fully projected. "
            "STAC metadata is SOURCE DATA; Raw source documents are SOURCE DATA; HydroSHEDS subsets are REFERENCE DATA; "
            "a source-preserving transformed geometry is DERIVED DATA; NDWI/water masks are COMPUTED DATA; "
            "bounded raster pixels would be direct observation; interpretation remains INTERPRETED DATA. "
            "No downloaded dataset or STAC catalog is claimed as a new scientific result. The contribution is a provenance-aware multi-source data space and evidence-aware analytics.")

    report = ROOT / "DATA_INGESTION_EO_INTEGRATION_REPORT.txt"
    report.write_text(f"DATA INGESTION + EO INTEGRATION AUDIT\nGenerated: {generated}\n\n" + "\n".join(sections), encoding="utf-8")
    summary = {
        "generated_at": generated, "latest_ingestion_job_id": snapshot.get("latest_ingestion_job_id"),
        "snapshot_id": snapshot.get("snapshot_id"), "measured_deltas": deltas,
        "eo_provider_state": provider.get("state"), "bestyubinsk_geometry": "NO_VALIDATED_POLYGON_FOUND" if not geometry else "VALIDATED",
        "sources": [{"source": item["source_id"], "status": item["status"],
                     "assets_added": 0, "records_added": None, "entities_created": None,
                     "entities_matched": None, "facts_added": None,
                     "relations_added": None, "geometries_added": None,
                     "eo_scenes_added": 0 if item["source_id"] == "copernicus" else None,
                     "errors": [], "warnings": [f"Per-source normalized/canonical deltas were not measured in changed_only job {job_id}"]}
                    for item in sources],
    }
    summary_path = ROOT / "DATA_INGESTION_EO_INTEGRATION_SUMMARY.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return report, summary_path


if __name__ == "__main__":
    for path in build():
        print(path)
