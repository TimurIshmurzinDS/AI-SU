from __future__ import annotations

import hashlib
import json
import threading
import zipfile

import numpy as np
import pytest
from affine import Affine
from rasterio.io import MemoryFile
from shapely.geometry import box, mapping

from scripts.audit_open_water_tile_replay import (
    replay_archived_month,
    replay_archived_tile,
    write_receipt,
)


JOB = "open-s2-replay-test"
MONTH = "2024-05"
TILE = "tile-test"
SCENE_ID = "S2B_43TDM_20240517_0_L2A"
METADATA_SHA = "a" * 64
SCENE_GEOMETRY = mapping(box(70, 45, 71, 46))


def _signed(document):
    digest = hashlib.sha256(json.dumps(
        document, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()
    return {**document, "_sha256": digest}


def _raster_bytes(classification, source_indices):
    memory = MemoryFile()
    with memory.open(
        driver="GTiff", width=2, height=2, count=2, dtype="uint16",
        crs="EPSG:6933", transform=Affine(10, 0, 0, 0, -10, 20),
    ) as raster:
        raster.write(np.asarray(classification, dtype="uint16"), 1)
        raster.write(np.asarray(source_indices, dtype="uint16"), 2)
    contents = memory.read()
    memory.close()
    return contents


def _fixture(tmp_path, classification=((2, 1), (1, 2)), *, sources=None,
             source_indices=((1, 1), (1, 1)), summary_overrides=None, tile_count=1):
    archive_path = tmp_path / "tile-replay.zip"
    root = f"AI-SU_OPEN_WATER/archive/{JOB}"
    month_root = f"{root}/months/{MONTH}/"
    tile = {
        "tile_id": TILE, "width": 2, "height": 2, "crs": "EPSG:6933",
        "transform": [10, 0, 0, 0, -10, 20], "pixel_area_m2": 100,
        "geometry": SCENE_GEOMETRY,
        "geometry_projected": mapping(box(0, 0, 20, 20)),
    }
    scene = {
        "scene_id": SCENE_ID, "metadata_sha256": METADATA_SHA,
        "acquisition_datetime": "2024-05-17T05:00:00Z", "cloud_cover": 12.0,
        "geometry": SCENE_GEOMETRY, "bands": {"green": {}, "nir": {}, "scl": {}},
    }
    tiles = [{**tile, "tile_id": TILE if index == 0 else f"tile-{index}"}
             for index in range(tile_count)]
    plan = _signed({"months": [MONTH], "grid": {"tiles": tiles}})
    plan_raw = json.dumps(plan).encode()
    result = _signed({"job_id": JOB, "month": MONTH,
                     "plan_sha256": hashlib.sha256(plan_raw).hexdigest(),
                     "summary": {"target_mask_tiles": [{"tile_id": item["tile_id"]} for item in tiles]}})
    catalogue = _signed({"scenes": [scene]})
    default_sources = [{
        "scene_id": SCENE_ID, "metadata_sha256": METADATA_SHA,
        "acquisition_datetime": scene["acquisition_datetime"],
        "source_index": 1, "selected_pixels": 4,
    }]
    raster = _raster_bytes(classification, source_indices)
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(root + "/plan.json", json.dumps(plan))
        archive.writestr(month_root + "result.json", json.dumps(result))
        archive.writestr(month_root + "catalogue.json", json.dumps(catalogue))
        for item in tiles:
            summary = {"tile_id": item["tile_id"],
                       "sources": default_sources if sources is None else sources}
            summary.update(summary_overrides or {})
            sidecar = _signed({"summary": summary, "raster_sha256": hashlib.sha256(raster).hexdigest()})
            archive.writestr(month_root + item["tile_id"] + ".json", json.dumps(sidecar))
            archive.writestr(month_root + item["tile_id"] + ".tif", raster)
    return archive_path


def _reader(scene, tile):
    return {
        "green": np.array([[0.2, 0.1], [0.1, 0.2]], dtype="float32"),
        "nir": np.array([[0.05, 0.2], [0.1, 0.1]], dtype="float32"),
        "scl": np.full((2, 2), 4, dtype="uint8"),
        "valid": np.ones((2, 2), dtype=bool),
    }


def test_tile_replay_recreates_class_and_scene_index_arrays(tmp_path):
    archive = _fixture(tmp_path)

    result = replay_archived_tile(archive, JOB, MONTH, TILE, reader=_reader)

    assert result["status"] == "PASS"
    assert result["classification_exact_match"] is True
    assert result["source_index_exact_match"] is True
    assert result["checked_pixels"] == 4
    assert result["replayed_sources"] == [{
        "scene_id": SCENE_ID, "source_index": 1, "selected_pixels": 4,
        "reader_window_sha256": result["replayed_sources"][0]["reader_window_sha256"],
    }]
    assert len(result["replayed_sources"][0]["reader_window_sha256"]) == 64


def test_tile_replay_rejects_classification_that_source_replay_does_not_reproduce(tmp_path):
    archive = _fixture(tmp_path, classification=((1, 1), (1, 1)))

    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_CLASSIFICATION_MISMATCH"):
        replay_archived_tile(archive, JOB, MONTH, TILE, reader=_reader)


def test_tile_replay_reports_source_read_failure_before_comparing_empty_replay(tmp_path):
    archive = _fixture(tmp_path)

    def unavailable_reader(scene, tile):
        raise OSError("source unavailable")

    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_SOURCE_READ_FAILURE"):
        replay_archived_tile(archive, JOB, MONTH, TILE, reader=unavailable_reader)


def test_tile_with_no_source_windows_is_reproducible_only_as_explicit_no_data(tmp_path):
    archive = _fixture(
        tmp_path, classification=((0, 255), (0, 255)), sources=[],
        source_indices=((0, 0), (0, 0)),
        summary_overrides={"quality_state": "NO_DATA", "valid_pixels": 0,
                           "water_pixels": 0, "water_area_km2": None,
                           "unknown_pixels": 2, "failed_scenes": []},
    )

    result = replay_archived_tile(
        archive, JOB, MONTH, TILE,
        reader=lambda *_: pytest.fail("no-source tile must not issue raster reads"),
    )

    assert result["status"] == "PASS"
    assert result["classification_exact_match"] is True
    assert result["source_index_exact_match"] is True
    assert result["replayed_sources"] == []
    assert result["interpretation"] == "NO_SOURCE_WINDOWS_UNOBSERVED_TILE_ONLY"


def test_tile_with_no_source_windows_accepts_explicit_ice_limited_no_observation(tmp_path):
    archive = _fixture(
        tmp_path, classification=((0, 255), (0, 255)), sources=[],
        source_indices=((0, 0), (0, 0)),
        summary_overrides={"quality_state": "ICE_LIMITED", "valid_pixels": 0,
                           "water_pixels": 0, "water_area_km2": None,
                           "unknown_pixels": 2, "ice_unresolved_pixels": 2,
                           "quality_flags": ["ICE_LIMITED"], "failed_scenes": []},
    )

    result = replay_archived_tile(archive, JOB, MONTH, TILE)

    assert result["status"] == "PASS"
    assert result["replayed_sources"] == []
    assert result["interpretation"] == "NO_SOURCE_WINDOWS_UNOBSERVED_TILE_ONLY"


def test_no_source_tile_cannot_claim_observed_water_or_land(tmp_path):
    archive = _fixture(
        tmp_path, classification=((2, 255), (0, 255)), sources=[],
        source_indices=((0, 0), (0, 0)),
        summary_overrides={"quality_state": "NO_DATA", "valid_pixels": 0,
                           "water_pixels": 0, "water_area_km2": None,
                           "unknown_pixels": 2, "failed_scenes": []},
    )

    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_EMPTY_SOURCE_TILE_NOT_EMPTY"):
        replay_archived_tile(archive, JOB, MONTH, TILE)


def test_ice_limited_empty_tile_requires_explicit_ice_quality_evidence(tmp_path):
    archive = _fixture(
        tmp_path, classification=((0, 255), (0, 255)), sources=[],
        source_indices=((0, 0), (0, 0)),
        summary_overrides={"quality_state": "ICE_LIMITED", "valid_pixels": 0,
                           "water_pixels": 0, "water_area_km2": None,
                           "unknown_pixels": 2, "failed_scenes": []},
    )

    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_EMPTY_SOURCE_TILE_NOT_EMPTY"):
        replay_archived_tile(archive, JOB, MONTH, TILE)


def test_tile_replay_failure_reports_only_sanitized_source_diagnostics(tmp_path):
    archive = _fixture(tmp_path)

    def unavailable_reader(scene, tile):
        error = OSError("signed URL contains SECRET_TOKEN and https://private.invalid/?sig=secret")
        error.eo_diagnostic = {
            "stage": "WINDOW_READ_B03", "error_code": "S3_ENDPOINT_ERROR",
            "http_status": 503,
        }
        raise error

    with pytest.raises(ValueError) as raised:
        replay_archived_tile(archive, JOB, MONTH, TILE, reader=unavailable_reader)

    assert "S3_ENDPOINT_ERROR@WINDOW_READ_B03" in str(raised.value)
    assert "SECRET_TOKEN" not in str(raised.value)
    assert "private.invalid" not in str(raised.value)


def test_month_replay_reuses_one_archive_and_requires_exact_tile_set(tmp_path):
    archive = _fixture(tmp_path)

    result = replay_archived_month(archive, JOB, MONTH, reader=_reader)

    assert result["status"] == "PASS"
    assert result["checked_tiles"] == 1
    assert result["expected_tiles"] == 1
    assert result["classification_exact_tiles"] == 1
    assert result["source_index_exact_tiles"] == 1
    assert result["scene_tile_links"] == 1
    assert result["scientific_validation"] == "COMPUTED_UNVALIDATED"


def test_month_replay_runs_independent_tiles_concurrently_and_preserves_exact_result(tmp_path):
    archive = _fixture(tmp_path, tile_count=2)
    barrier = threading.Barrier(2)
    lock = threading.Lock()
    active = 0
    maximum_active = 0

    def concurrent_reader(scene, tile):
        nonlocal active, maximum_active
        with lock:
            active += 1
            maximum_active = max(maximum_active, active)
        try:
            barrier.wait(timeout=5)
            return _reader(scene, tile)
        finally:
            with lock:
                active -= 1

    sequential = replay_archived_month(archive, JOB, MONTH, reader=_reader)
    result = replay_archived_month(archive, JOB, MONTH, reader=concurrent_reader, workers=2)

    assert maximum_active == 2
    assert result["status"] == "PASS"
    assert result["expected_tiles"] == result["checked_tiles"] == 2
    assert result["classification_exact_tiles"] == result["source_index_exact_tiles"] == 2
    assert result["checked_pixels"] == 8
    assert result["scene_tile_links"] == 2
    assert result == sequential


def test_month_replay_rejects_configured_tile_ceiling_above_200(tmp_path):
    archive = _fixture(tmp_path)

    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_ARGUMENT_INVALID"):
        replay_archived_month(archive, JOB, MONTH, reader=_reader, max_tiles=201)


def test_month_replay_keeps_plan_order_when_later_tile_finishes_first(tmp_path, monkeypatch):
    from scripts import audit_open_water_tile_replay as tile_replay

    archive = _fixture(tmp_path, tile_count=2)
    original = tile_replay.replay_archived_tile
    later_finished = threading.Event()
    finish_order = []
    lock = threading.Lock()

    def reverse_finish(path, job_id, month, tile_id, **kwargs):
        if tile_id == TILE:
            assert later_finished.wait(timeout=5)
            result = original(path, job_id, month, tile_id, **kwargs)
        else:
            result = original(path, job_id, month, tile_id, **kwargs)
            later_finished.set()
        with lock:
            finish_order.append(tile_id)
        return result

    monkeypatch.setattr(tile_replay, "replay_archived_tile", reverse_finish)
    result = replay_archived_month(archive, JOB, MONTH, reader=_reader, workers=2)

    assert finish_order == ["tile-1", TILE]
    assert [source["tile_id"] for source in result["replayed_sources"]] == [TILE, "tile-1"]


@pytest.mark.parametrize("workers", [0, -1, 5, True])
def test_month_replay_rejects_worker_count_outside_safe_bounds(tmp_path, workers):
    archive = _fixture(tmp_path)

    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_WORKER_COUNT_INVALID"):
        replay_archived_month(archive, JOB, MONTH, reader=_reader, workers=workers)


def test_receipt_is_persisted_as_json_without_overwriting_existing_evidence(tmp_path):
    output = tmp_path / "receipt.json"
    receipt = {"status": "PASS", "checked_tiles": 126}

    write_receipt(output, receipt)

    assert json.loads(output.read_text(encoding="utf-8")) == receipt
    with pytest.raises(FileExistsError):
        write_receipt(output, {"status": "FAIL"})
    assert json.loads(output.read_text(encoding="utf-8")) == receipt
