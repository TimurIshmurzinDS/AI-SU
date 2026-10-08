from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from backend.eo.catalog import EOCatalog
from backend.eo.geometry import validate_aoi
from backend.eo import imports


def _real_geotiff(path: Path, *, scl_value: int = 4) -> None:
    transform = from_origin(75.0, 44.1, 0.001, 0.001)
    with rasterio.open(path, "w", driver="GTiff", width=20, height=20, count=3,
                       dtype="float32", crs="EPSG:4326", transform=transform,
                       nodata=-9999, tiled=True) as dataset:
        dataset.write(np.full((20, 20), 8000, dtype="float32"), 1)
        dataset.write(np.full((20, 20), 2000, dtype="float32"), 2)
        dataset.write(np.full((20, 20), scl_value, dtype="float32"), 3)


def _record(path: Path) -> dict:
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"asset_id": "asset-eo-" + checksum[:24], "sha256": checksum,
            "original_filename": path.name, "size_bytes": path.stat().st_size,
            "internal_path": str(path)}


def test_real_raster_local_preview_processing_and_idempotency(tmp_path, monkeypatch):
    raster = tmp_path / "operator_scene.tif"
    _real_geotiff(raster)
    runtime_catalog = EOCatalog(tmp_path / "catalog")
    monkeypatch.setattr(imports, "catalog", runtime_catalog)
    polygon = {"type": "Polygon", "coordinates": [[
        [75.002, 44.082], [75.018, 44.082], [75.018, 44.098],
        [75.002, 44.098], [75.002, 44.082],
    ]]}
    aoi = validate_aoi("https://aiforenergy.kz/id/entity/test_reservoir", polygon, "test-fixture")
    monkeypatch.setattr(imports, "resolve_canonical_aoi", lambda _iri: aoi)
    monkeypatch.setattr(imports, "save_water_artifact", lambda *_args, **_kwargs: {"artifact_id": "eo-" + "a" * 24})
    monkeypatch.setattr(imports, "save_mask_raster", lambda *_args, **_kwargs: {"path": str(tmp_path / "mask.tif")})
    monkeypatch.setattr(imports, "publish", lambda _scene, _run, rows: {"state": "PUBLISHED", "rows": len(rows)})
    monkeypatch.setattr("backend.eo.graph.publish_provenance",
                        lambda _scene, _run, rows: {"state": "PUBLISHED", "rows": len(rows)})

    preview = imports.build_local_preview([_record(raster)])
    assert preview["ready_for_processing"] is False
    assert "EXPLICIT_GREEN_NIR_MAPPING_REQUIRED" in preview["blockers"]
    asset_id = preview["files"][0]["asset_id"]
    config = {
        "entity_iri": aoi.entity_iri, "acquisition_datetime": "2025-06-15T10:30:00Z",
        "threshold": 0.0, "band_mapping": {
            "green": {"asset_id": asset_id, "band": 1, "scale": 0.0001, "offset": 0,
                      "radiometry_confirmed": True},
            "nir": {"asset_id": asset_id, "band": 2, "scale": 0.0001, "offset": 0,
                    "radiometry_confirmed": True},
            "quality": {"asset_id": asset_id, "band": 3, "scale": 1, "offset": 0},
        },
    }
    result = imports.process_import(preview_id=preview["preview_id"], scene_id=None, config=config)
    assert result["state"] == "COMPLETED"
    assert result["cache"] == "MISS"
    metrics = {row["metric"]: row for row in result["observations"]}
    assert abs(metrics["ndwi_mean"]["value"] - 0.6) < 1e-6
    assert metrics["water_fraction_valid"]["value"] == 1.0
    assert metrics["water_area_valid_aoi_km2"]["value"] > 0
    assert all(row["scientific_validation_status"] == "COMPUTED_UNVALIDATED"
               for row in result["observations"])

    repeated = imports.process_import(preview_id=preview["preview_id"], scene_id=None, config=config)
    assert repeated["cache"] == "HIT"
    assert repeated["run"]["processing_run_id"] == result["run"]["processing_run_id"]


def test_unknown_radiometry_is_a_blocker(tmp_path, monkeypatch):
    raster = tmp_path / "unknown.tif"
    _real_geotiff(raster)
    runtime_catalog = EOCatalog(tmp_path / "catalog")
    monkeypatch.setattr(imports, "catalog", runtime_catalog)
    preview = imports.build_local_preview([_record(raster)])
    asset_id = preview["files"][0]["asset_id"]
    config = {"entity_iri": "https://aiforenergy.kz/id/entity/test_reservoir",
              "acquisition_datetime": "2025-06-15T10:30:00Z", "band_mapping": {
                  "green": {"asset_id": asset_id, "band": 1, "scale": 1, "offset": 0},
                  "nir": {"asset_id": asset_id, "band": 2, "scale": 1, "offset": 0},
              }}
    try:
        imports._local_scene(runtime_catalog.get("previews", preview["preview_id"]), config)
    except ValueError as exc:
        assert str(exc) == "RADIOMETRY_SCALE_OFFSET_CONFIRMATION_REQUIRED"
    else:
        raise AssertionError("unknown radiometry must block processing")
