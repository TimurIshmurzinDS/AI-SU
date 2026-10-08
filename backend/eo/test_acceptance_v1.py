from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import rasterio
from rasterio.transform import from_origin
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from backend.analytics import service as analytics_service
from backend.eo import graph, imports, routes
from backend.eo import agent_bridge
from backend.agent_hub.adaptive_evidence import EvidenceType
from backend.eo.artifacts import save_water_artifact
from backend.eo.catalog import EOCatalog
from backend.eo.geometry import validate_aoi
from backend.eo.models import EOScene, RasterWindow
from backend.eo.processing import area_record, compute_water_extent
from backend.ingestion.jobs.schemas import IngestionJobCreate, IngestionJobStatus, IngestionMode
from backend.ingestion.jobs.service import IngestionJobService


ENTITY = "https://aiforenergy.kz/id/entity/test_reservoir"


def _row(identifier: str, *, current: bool) -> dict:
    return {
        "observation_id": identifier, "canonical_entity_id": ENTITY,
        "scene_id": "scene-test", "acquisition_datetime": "2025-05-16T00:00:00Z",
        "aoi_spatial_id": "geom-test", "aoi_checksum": "test", "metric": "ndwi_mean",
        "value": 0.5, "unit": "1", "measurement_scope": "PHYSICAL_GEOMETRY",
        "scene_coverage_fraction": 1.0, "valid_coverage_fraction": 1.0,
        "quality_status": "USABLE" if current else "SUPERSEDED_UNCALIBRATED",
        "scientific_validation_status": ("COMPUTED_UNVALIDATED" if current
                                           else "INVALIDATED_PROCESSING_PROFILE"),
        "source_asset_id": "asset-test", "derived_artifact_id": "eo-" + "a" * 24,
        "processing_run_id": "run-v3" if current else "run-v2",
        "method_version": "ndwi-b03-b08-v3" if current else "ndwi-b03-b08-v2",
        "parameters_hash": identifier, "definition": "test", "denominator": "valid pixels",
    }


def test_current_observations_and_csv_exclude_invalidated_history(tmp_path, monkeypatch):
    runtime = EOCatalog(tmp_path / "catalog")
    runtime.save_observations([_row("current", current=True), _row("legacy", current=False)])
    current, current_total = runtime.observations(limit=20)
    history, history_total = runtime.observations(include_history=True, limit=20)
    assert current_total == 1 and current[0]["method_version"] == "ndwi-b03-b08-v3"
    assert current[0]["scientific_validation_status"] == "COMPUTED_UNVALIDATED"
    assert history_total == 2

    monkeypatch.setattr(routes, "catalog", runtime)
    normal_csv = bytes(routes.observations_csv(
        entity_id=None, metric=None, quality=None, start=None, end=None,
        include_history=False,
    ).body).decode("utf-8-sig")
    audit_csv = bytes(routes.observations_csv(
        entity_id=None, metric=None, quality=None, start=None, end=None,
        include_history=True,
    ).body).decode("utf-8-sig")
    assert "ndwi-b03-b08-v3" in normal_csv
    assert "ndwi-b03-b08-v2" not in normal_csv
    assert "ndwi-b03-b08-v2" in audit_csv


def test_analytics_query_applies_metric_filter_and_order(monkeypatch):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with eng.begin() as connection:
        connection.execute(text(
            "CREATE TABLE eo_current(acquisition_datetime TEXT, metric TEXT, value REAL)"
        ))
        connection.execute(text(
            "INSERT INTO eo_current VALUES "
            "('2025-05-17T00:00:00Z', 'water_area_valid_aoi_km2', 2.0), "
            "('2025-05-16T00:00:00Z', 'water_area_valid_aoi_km2', 1.0), "
            "('2025-05-16T00:00:00Z', 'ndwi_mean', 0.5)"
        ))
    dataset = {"name": "eo_current", "label": "EO", "columns": [
        {"name": "acquisition_datetime", "label": "Date", "kind": "datetime"},
        {"name": "metric", "label": "Metric", "kind": "text"},
        {"name": "value", "label": "Value", "kind": "numeric"},
    ]}
    monkeypatch.setattr(analytics_service, "engine", lambda: eng)
    monkeypatch.setattr(analytics_service, "catalog",
                        lambda include_counts=False: {"datasets": [dataset]})
    result = analytics_service.execute_query({
        "dataset": "eo_current", "dimensions": ["acquisition_datetime"],
        "measures": [{"field": "value", "aggregation": "none", "alias": "value"}],
        "filters": [{"field": "metric", "operator": "eq",
                     "value": "water_area_valid_aoi_km2"}],
        "order_by": [{"field": "acquisition_datetime", "direction": "asc"}],
    })
    assert [row["value"] for row in result["rows"]] == [1.0, 2.0]


def test_agent_evidence_keeps_current_computed_unvalidated_and_excludes_v2(tmp_path, monkeypatch):
    runtime = EOCatalog(tmp_path / "catalog")
    current = {**_row("current-area", current=True),
               "metric": "water_area_valid_aoi_km2", "unit": "km2"}
    legacy = {**_row("legacy-area", current=False),
              "metric": "water_area_valid_aoi_km2", "unit": "km2"}
    runtime.save_observations([current, legacy])
    monkeypatch.setattr(agent_bridge, "catalog", runtime)
    monkeypatch.setattr(agent_bridge.graph_service, "graph_search", lambda *_args, **_kwargs: {
        "results": [{"iri": ENTITY, "type": "Reservoir", "label": "Test reservoir"}],
    })
    monkeypatch.setattr(agent_bridge.eo_service, "resolve_canonical_aoi", lambda _iri: object())
    requirement = SimpleNamespace(id="req-eo", type=EvidenceType.EARTH_OBSERVATION,
                                  period=None, parameter="surface_water_area")
    trace, evidence, missing = agent_bridge.collect_eo_for_agent(
        "show water area", {"entities": ["Test reservoir"]}, [requirement],
    )
    rows = evidence[0].value["observations"]
    assert trace["processing_jobs_started"] == 0 and not missing
    assert [row["method_version"] for row in rows] == ["ndwi-b03-b08-v3"]
    assert evidence[0].metadata["scientific_validation_status"] == "COMPUTED_UNVALIDATED"


def test_graph_reconciliation_is_idempotent_and_links_full_provenance(monkeypatch):
    updates: list[str] = []

    class Client:
        def __init__(self, **_kwargs):
            pass

        def update(self, sparql: str) -> None:
            updates.append(sparql)

    monkeypatch.setattr(graph, "GraphDBClient", Client)
    scene = {"scene_id": "scene-test", "acquisition_datetime": "2025-05-16T00:00:00Z"}
    run = {"processing_run_id": "run-v3", "canonical_entity_id": ENTITY,
           "aoi_spatial_id": "geom-test", "method_version": "ndwi-b03-b08-v3"}
    row = _row("observation-v3", current=True)
    first = graph.publish_provenance(scene, run, [row])
    second = graph.publish_provenance(scene, run, [row])
    assert first == second == {"state": "PUBLISHED", "subjects": 4, "pixel_nodes": 0}
    assert updates[0] == updates[1]
    assert "aboutEntity" in updates[0] and "usesAOI" in updates[0]
    assert "prov#used" in updates[0] and "prov#generated" in updates[0]
    assert "scientificValidationStatus" in updates[0]


def _write_raster(path: Path) -> None:
    with rasterio.open(path, "w", driver="GTiff", width=10, height=10, count=2,
                       dtype="float32", crs="EPSG:4326",
                       transform=from_origin(75.0, 44.1, 0.001, 0.001), nodata=-9999) as dataset:
        dataset.write(np.full((10, 10), 8000, dtype="float32"), 1)
        dataset.write(np.full((10, 10), 2000, dtype="float32"), 2)


def test_concurrent_identical_imports_leave_one_run_and_five_observations(tmp_path, monkeypatch):
    raster = tmp_path / "scene.tif"
    _write_raster(raster)
    digest = hashlib.sha256(raster.read_bytes()).hexdigest()
    runtime = EOCatalog(tmp_path / "catalog")
    monkeypatch.setattr(imports, "catalog", runtime)
    aoi = validate_aoi(ENTITY, {"type": "Polygon", "coordinates": [[
        [75.001, 44.091], [75.009, 44.091], [75.009, 44.099],
        [75.001, 44.099], [75.001, 44.091],
    ]]}, "concurrency-test")
    monkeypatch.setattr(imports, "resolve_canonical_aoi", lambda _iri: aoi)
    monkeypatch.setattr(imports, "save_water_artifact",
                        lambda *_args, **_kwargs: {"artifact_id": "eo-" + "a" * 24})
    monkeypatch.setattr(imports, "save_mask_raster", lambda *_args, **_kwargs: {"path": "mask.tif"})
    monkeypatch.setattr(imports, "publish",
                        lambda _scene, _run, rows: {"state": "PUBLISHED", "rows": len(rows)})
    monkeypatch.setattr(graph, "publish_provenance",
                        lambda _scene, _run, rows: {"state": "PUBLISHED", "rows": len(rows)})
    preview = imports.build_local_preview([{
        "asset_id": "asset-" + digest[:24], "sha256": digest,
        "original_filename": raster.name, "size_bytes": raster.stat().st_size,
        "internal_path": str(raster),
    }])
    asset = preview["files"][0]["asset_id"]
    config = {"entity_iri": ENTITY, "acquisition_datetime": "2025-05-16T00:00:00Z",
              "band_mapping": {
                  "green": {"asset_id": asset, "band": 1, "scale": 0.0001,
                            "offset": 0, "radiometry_confirmed": True},
                  "nir": {"asset_id": asset, "band": 2, "scale": 0.0001,
                          "offset": 0, "radiometry_confirmed": True},
              }}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: imports.process_import(
            preview_id=preview["preview_id"], scene_id=None, config=config), range(2)))
    assert len({item["run"]["processing_run_id"] for item in results}) == 1
    assert len(runtime.list("runs", limit=20)) == 1
    observations, total = runtime.observations(include_history=True, limit=20)
    assert total == 5 and len({row["observation_id"] for row in observations}) == 5


def test_interrupted_job_recovers_as_persisted_failure_without_partial_result(tmp_path):
    service = IngestionJobService(tmp_path / "jobs")
    job = service.create(IngestionJobCreate(
        source_type="satellite", mode=IngestionMode.MANUAL,
        metadata={"stage": "saving_artifacts", "progress_percent": 70},
    ))
    service.update_status(job.id, IngestionJobStatus.PROCESSING)
    job.result = {"state": "COMPLETED", "artifact": {"artifact_id": "partial"}}
    service._save(job)

    recovered = IngestionJobService(tmp_path / "jobs").get(job.id)
    assert recovered is not None
    assert recovered.status == IngestionJobStatus.FAILED
    assert recovered.error == "WORKER_RESTARTED_DURING_PROCESSING"
    assert recovered.result is None and recovered.metadata["stage"] == "failed"
    persisted = IngestionJobService(tmp_path / "jobs").get(job.id)
    assert persisted is not None and persisted.status == IngestionJobStatus.FAILED


def test_content_addressed_artifact_is_not_overwritten_by_new_run_provenance(tmp_path):
    geometry = {"type": "Polygon", "coordinates": [[
        [75.0, 44.09], [75.01, 44.09], [75.01, 44.1], [75.0, 44.1], [75.0, 44.09],
    ]]}
    window = RasterWindow(
        green=np.full((10, 10), 0.8), nir=np.full((10, 10), 0.2),
        transform=(0.001, 0, 75.0, 0, -0.001, 44.1), crs="EPSG:4326",
    )
    result = compute_water_extent(window, geometry)
    scene = EOScene("manual_upload", "test", "scene-test", "2025-05-16T00:00:00Z",
                    (75.0, 44.09, 75.01, 44.1), geometry, None, {}, "manual-upload")
    record_v2 = area_record(result, scene_id=scene.scene_id, aoi_id="geom-test",
                            acquired_at=scene.acquisition_datetime, scl_used=False)
    record_v2 = replace(record_v2, implementation="ndwi-b03-b08-v2",
                        parameters={**record_v2.parameters, "radiometry": "missing"})
    first = save_water_artifact(scene, ENTITY, result, record_v2,
                                root=tmp_path / "derived", manifest_root=tmp_path / "manifests")
    vector = tmp_path / "derived" / "derived_vectors" / f"{first['artifact_id']}.geojson"
    provenance = vector.with_suffix(".provenance.json")
    before = (vector.read_bytes(), provenance.read_bytes())
    record_v3 = replace(record_v2, implementation="ndwi-b03-b08-v3",
                        parameters={**record_v2.parameters, "radiometry": "baseline-5.11"})
    second = save_water_artifact(scene, ENTITY, result, record_v3,
                                 root=tmp_path / "derived", manifest_root=tmp_path / "manifests")
    assert second["artifact_id"] == first["artifact_id"]
    assert (vector.read_bytes(), provenance.read_bytes()) == before

    runtime = EOCatalog(tmp_path / "catalog")
    runtime.save_run({"processing_run_id": "run-v2", "provenance": {"parameters": record_v2.parameters}})
    runtime.save_run({"processing_run_id": "run-v3", "provenance": {"parameters": record_v3.parameters}})
    assert runtime.get("runs", "run-v2")["provenance"] != runtime.get("runs", "run-v3")["provenance"]
