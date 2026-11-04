from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import pytest
from affine import Affine
from pyproj import Transformer
from rasterio.io import MemoryFile
from shapely.geometry import box, mapping
from shapely.ops import transform as transform_geometry

from scripts.audit_open_water_association import (
    _associate_all_classified_water,
    audit_archive_month,
)


def _encoded(document: dict) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _hash(document: dict) -> str:
    return hashlib.sha256(_encoded(document)).hexdigest()


def _raster_bytes(values: np.ndarray, *, dtype: str, nodata=None) -> bytes:
    stream = MemoryFile()
    with stream.open(driver="GTiff", width=values.shape[1], height=values.shape[0], count=1,
                     dtype=dtype, crs="EPSG:6933", transform=Affine(10, 0, 0, 0, -10, 20),
                     nodata=nodata, compress="deflate") as dataset:
        dataset.write(values.astype(dtype), 1)
    data = stream.read()
    stream.close()
    return data


def _fixture_archive(path: Path, *, scope="BALKHASH_LAKE", geometry_hash_mismatch=False) -> Path:
    tile_id = "tile-test"
    projected = box(0, 0, 40, 20)
    inverse = Transformer.from_crs("EPSG:6933", "EPSG:4326", always_xy=True).transform
    geographic = transform_geometry(inverse, projected)
    seed = transform_geometry(inverse, box(0, 0, 20, 20))
    classification = np.array([[2, 2, 1, 2], [1, 2, 1, 1]], dtype="uint16")
    raster = _raster_bytes(classification, dtype="uint16")
    tile = {
        "tile_id": tile_id, "width": 4, "height": 2, "crs": "EPSG:6933",
        "transform": [10, 0, 0, 0, -10, 20], "pixel_area_m2": 100,
        "geometry": mapping(geographic), "geometry_projected": mapping(projected),
    }
    plan = {
        "schema": "open-archive-job/v1", "months": ["2025-03"],
        "grid": {"tiles": [tile], "geometry_sha256": _hash(mapping(geographic))},
        "provenance": {
            "scope": scope,
            "component_id": "balkhash-search-envelope-5km-v1",
            "geometry_sha256": "a" * 64 if geometry_hash_mismatch else _hash(mapping(geographic)),
        },
        "target_association": "CONNECTED_TO_REFERENCE_SEED",
        "reference_seed": {"component_id": "balkhash-physical-reference-v1",
                           "geometry": mapping(seed), "geometry_sha256": _hash(mapping(seed))},
    }
    plan_bytes = _encoded({**plan, "_sha256": _hash(plan)})
    seed_doc = plan["reference_seed"]
    from backend.eo.full_extent import associate_target_water

    association = associate_target_water([{"tile": tile, "classification": classification}], seed_doc["geometry"])
    target_values = np.where(classification == 255, 255, association["masks"][tile_id].astype("uint8"))
    target = _raster_bytes(target_values, dtype="uint8", nodata=255)
    result_summary = {
        "month": "2025-03", "state": "COMPLETE", "target_association": plan["target_association"],
        "association_method": association["association_method"],
        "water_area_km2": association["target_water_area_km2"],
        "candidate_water_area_km2": association["candidate_water_area_km2"],
        "excluded_disconnected_water_area_km2": association["excluded_disconnected_water_area_km2"],
        "association_selected_pixels": association["selected_pixel_count"],
        "association_candidate_pixels": association["candidate_water_pixel_count"],
        "target_mask_tiles": [{"tile_id": tile_id, "relative_path": f"months/2025-03/{tile_id}.target.tif",
                               "sha256": hashlib.sha256(target).hexdigest()}],
    }
    result = {"schema": "open-archive-month-result/v1", "job_id": "open-s2-fixture",
              "month": "2025-03", "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
              "summary": result_summary}
    result_bytes = _encoded({**result, "_sha256": _hash(result)})
    tile_summary = {"water_area_km2": association["candidate_water_area_km2"], "unknown_area_km2": 0.0}
    tile_doc = {"summary": tile_summary, "raster_sha256": hashlib.sha256(raster).hexdigest()}
    tile_bytes = _encoded({**tile_doc, "_sha256": _hash(tile_doc)})

    root = "AI-SU_OPEN_WATER/archive/open-s2-fixture/"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(root + "plan.json", plan_bytes)
        archive.writestr(root + "months/2025-03/result.json", result_bytes)
        archive.writestr(root + f"months/2025-03/{tile_id}.json", tile_bytes)
        archive.writestr(root + f"months/2025-03/{tile_id}.tif", raster)
        archive.writestr(root + f"months/2025-03/{tile_id}.target.tif", target)
    return path


def test_audit_replays_balkhash_connected_water_and_checks_saved_target_mask(tmp_path):
    archive = _fixture_archive(tmp_path / "fixture.zip")

    result = audit_archive_month(archive, "open-s2-fixture", "2025-03")

    assert result["status"] == "PASS"
    assert result["scope"] == "BALKHASH_LAKE"
    assert result["target_water_area_km2"] == pytest.approx(0.0003)
    assert result["candidate_water_area_km2"] == pytest.approx(0.0004)
    assert result["excluded_disconnected_water_area_km2"] == pytest.approx(0.0001)
    assert result["saved_target_masks_match_replay"] is True


def test_audit_refuses_to_apply_balkhash_seed_to_another_scope(tmp_path):
    archive = _fixture_archive(tmp_path / "wrong-scope.zip", scope="ILI_DELTA")

    with pytest.raises(ValueError, match="ARCHIVE_ASSOCIATION_SCOPE_MISMATCH"):
        audit_archive_month(archive, "open-s2-fixture", "2025-03")


def test_audit_rejects_provenance_geometry_hash_that_differs_from_the_grid(tmp_path):
    archive = _fixture_archive(tmp_path / "geometry-mismatch.zip", geometry_hash_mismatch=True)

    with pytest.raises(ValueError, match="ARCHIVE_ASSOCIATION_GEOMETRY_CHECKSUM_MISMATCH"):
        audit_archive_month(archive, "open-s2-fixture", "2025-03")


def test_all_classified_water_replay_includes_only_water_and_preserves_unknown():
    tile = {
        "tile_id": "tile-aoi",
        "width": 4,
        "height": 2,
        "crs": "EPSG:6933",
        "transform": [10, 0, 0, 0, -10, 20],
        "pixel_area_m2": 100,
        "geometry_projected": mapping(box(0, 0, 40, 20)),
    }
    classification = np.array([[2, 2, 1, 255], [0, 2, 255, 1]], dtype="uint16")

    replay = _associate_all_classified_water([{"tile": tile, "classification": classification}])

    assert replay["target_water_area_km2"] == pytest.approx(0.0003)
    assert replay["selected_pixel_count"] == 3
    assert replay["candidate_water_pixel_count"] == 3
    np.testing.assert_array_equal(
        replay["masks"]["tile-aoi"],
        np.array([[True, True, False, False], [False, True, False, False]]),
    )
