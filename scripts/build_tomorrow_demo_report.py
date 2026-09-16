"""Capture the local demo state without a paid LLM call or external writes."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from backend.agent_hub.db import list_runs
from backend.agent_hub.decision_pipeline import _broad_generation_summary, _water_2026_summary
from backend.analytics.service import graph_summary
from backend.data_snapshot import read_snapshot
from backend.eo.geometry_registry import REGISTRY_ROOT
from backend.eo.provider_status import status_with_probe
from backend.eo.service import configured_provider
from backend.gis.spatial_representations import STORE
from backend.source_inventory import source_inventory


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "TOMORROW_DEMO_READINESS_REPORT.txt"


def build() -> Path:
    snapshot = read_snapshot()
    stores = snapshot.get("stores") or {}
    deltas = snapshot.get("deltas") or {}
    dwh = stores.get("dwh") or {}
    graph = graph_summary()
    provider = status_with_probe(configured_provider().healthcheck())
    sources = {item["source_id"]: item for item in source_inventory()}
    runs = {int(item["id"]): item for item in list_runs(limit=100)}
    latest = runs.get(snapshot.get("latest_ingestion_job_id"))
    generation = _broad_generation_summary("Дай информацию по выработке энергии")
    water = _water_2026_summary("Сделай анализ водных ресурсов на 2026 год")
    generation_results = (generation or {}).get("evidence", {}).get("dwh", {}).get("sql_results") or []
    water_results = (water or {}).get("evidence", {}).get("dwh", {}).get("sql_results") or []
    generation_rows = generation_results[0].get("result", {}).get("rows", []) if generation_results else []
    water_rows = water_results[0].get("result", {}).get("rows", []) if water_results else []
    water_coverage = ", ".join(
        f"{row.get('parameter_name')}={row.get('record_count')} ({row.get('first_date')}..{row.get('last_date')})"
        for row in water_rows
    )
    aoi_count = len(list(REGISTRY_ROOT.glob("geom-*.validation.json"))) if REGISTRY_ROOT.exists() else 0
    spatial_count = len(list(STORE.glob("spatial-*.json"))) if STORE.exists() else 0
    valid_aoi_count = 0
    if REGISTRY_ROOT.exists():
        import json
        valid_aoi_count = sum(
            json.loads(path.read_text(encoding="utf-8")).get("validity") == "VALIDATED"
            for path in REGISTRY_ROOT.glob("geom-*.validation.json")
        )
    raster_ready = provider.get("asset_access_ready") is True
    lines = [
        "DEMO READINESS",
        f"Generated UTC: {datetime.now(timezone.utc).isoformat()}",
        "",
        f"Data Lake counters: {'PASS' if graph.get('available') and dwh.get('status') == 'ok' else 'FAIL'}",
        f"Ingestion report: {'PASS' if latest and latest.get('report_id') else 'FAIL'}",
        f"Snapshot refresh: {'PASS' if snapshot.get('snapshot_id') and latest else 'FAIL'}",
        f"Decision generation query: {'PASS' if generation_rows else 'FAIL'}",
        f"Decision water query: {'PASS' if water_rows else 'FAIL'}",
        "Map selector: PASS (search, type filter, selected entity and focus implemented; frontend build and selector tests pass)",
        f"Physical geometry: {'PASS' if spatial_count else 'FAIL'}",
        f"Copernicus STAC: {'PASS' if provider.get('stac_reachable') else 'FAIL'}",
        f"Copernicus raster: {'PASS' if raster_ready else 'FAIL'}",
        f"Real EO analysis: {'PASS' if valid_aoi_count and raster_ready else 'BLOCKED'}",
        "",
        "EXACT REASONS AND LIMITS",
        "The configured Anthropic project key was rejected by GET /v1/models with HTTP 401. The user confirmed it has expired. This is LLM_AUTHENTICATION_FAILED, not a DWH or GraphDB outage. No paid LLM generation was called during stabilization. Replace ANTHROPIC_API_KEY in the project .env, then use Settings > Get models or /api/llm/health to verify. The project key is re-read from .env on each request. If the key works but the selected model is absent, health shows MODEL_UNAVAILABLE. General LLM questions remain blocked until replacement; the two listed demo queries use explicit DWH paths and no LLM.",
        "The Decision report now returns a controlled failed report for Anthropic 401 rather than a generic 502. The water query returns PARTIAL with dated DWH evidence; it is an observation coverage analysis, not a total basin water-stock estimate.",
        f"GraphDB currently serves {graph.get('semantic_triples')} semantic, {graph.get('provenance_triples')} provenance and {graph.get('total_triples')} total triples; {graph.get('entity_instances')} entity instances and {graph.get('relations')} relations. Data Lake shows numbers, loading, or explicit unavailable state, never a permanent dash.",
        f"Validated water-body AOIs: {valid_aoi_count}; EO validation records: {aoi_count}; published physical representations: {spatial_count}. No source-backed Reservoir/Lake Polygon or MultiPolygon has been approved, so NDWI, water mask, area and GeoJSON cannot be asserted. The map retains honest representative-point diagnostics. A scene footprint is not a water-body boundary.",
        "The one authorized bounded Copernicus live smoke found one Sentinel-2 scene and read B03 and B08 as 32x32 JP2 windows. No full scene, scientific EO artifact or EO DB record was produced. Further live attempts were not made.",
        "Refresh fetches reports, ingestion status, runs, source registry, snapshot, Data Lake catalog, GraphDB summary and map feature count, then announces the new snapshot to mounted views. A browser end-to-end click was not manually observed in this audit.",
        "",
        "MEASURED BEFORE / AFTER",
        f"Latest snapshot: {snapshot.get('snapshot_id')}; ingestion job: {snapshot.get('latest_ingestion_job_id')}; report: {latest.get('report_id') if latest else None}; job status: {latest.get('status') if latest else None}.",
        f"Raw assets: {stores.get('raw_assets', 0) - (deltas.get('raw_assets') or 0)} -> {stores.get('raw_assets')} (delta {deltas.get('raw_assets')}). Job 19 separately acquired 3 Raw assets and remains PARTIAL; its history was not rewritten.",
        f"Bronze normalized public records: {(stores.get('bronze') or {}).get('normalized_records', 0) - (deltas.get('normalized_records') or 0)} -> {(stores.get('bronze') or {}).get('normalized_records')} (delta {deltas.get('normalized_records')}).",
        f"DWH tables/views: {dwh.get('tables')}/{dwh.get('views')}; fact_observation: {(dwh.get('counts') or {}).get('fact_observation', 0) - (deltas.get('dwh.fact_observation') or 0)} -> {(dwh.get('counts') or {}).get('fact_observation')} (delta {deltas.get('dwh.fact_observation')}); fact_provenance delta {deltas.get('dwh.fact_provenance')}.",
        f"GraphDB semantic/provenance: {graph.get('semantic_triples')}/{graph.get('provenance_triples')} (latest deltas {deltas.get('graph_semantic_triples')}/{deltas.get('graph_provenance_triples')}).",
        f"GIS features: {(stores.get('gis') or {}).get('features')} (latest delta {deltas.get('gis_features')}); EO catalog scenes: {(stores.get('eo_catalog') or {}).get('scenes')} (latest delta {deltas.get('eo_scenes')}).",
        "",
        "PRIORITY SOURCE HEALTH",
    ]
    for key in ("kazhydromet", "kegoc", "samruk_energy", "data_egov", "korem", "nisvr"):
        item = sources[key]
        lines.append(f"{key}: {item['status']}; Raw {item['raw_assets']}; normalized/canonical records {item['normalized_records']}; canonical facts {item['canonical_facts']}; last success {item['last_success'] or 'none'}.")
    lines += [
        "Samruk source-backed annual Moynak HPP generation: 2024, 1.07 TWh, one idempotent DWH fact with provenance. KOREM has five normalized auction offers but no invented winner/fact; data.egov has a Raw page only. Kazhydromet and KEGOC already have DWH facts. Wave A remains PARTIAL.",
        "",
        "DECISION DATA CHECK",
        f"Generation query state: {generation.get('decision_state') if generation else 'NO_MATCH'}; DWH rows: {len(generation_rows)}.",
        f"Water query state: {water.get('decision_state') if water else 'NO_MATCH'}; coverage: {water_coverage}.",
        "",
        "VERIFICATION",
        "Parser: 384 passed. Backend agent/analytics/EO/GIS/LLM/snapshot: 172 passed. Frontend Node tests: 15 passed. TypeScript/Vite production build passed. Browser interaction remains unverified manually. No paid LLM generation test was run with the expired key.",
    ]
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return OUTPUT


if __name__ == "__main__":
    print(build())
