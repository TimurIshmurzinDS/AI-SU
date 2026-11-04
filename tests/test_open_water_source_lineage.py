from __future__ import annotations

import hashlib
import json
import zipfile

import numpy as np
import pytest
from affine import Affine
from rasterio.io import MemoryFile

from scripts.audit_open_water_source_lineage import audit_month_source_lineage


def _canonical_sha(document):
    return hashlib.sha256(json.dumps(
        document, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()


def _signed(document):
    return {**document, "_sha256": _canonical_sha(document)}


def _raster_bytes(source_index):
    stream = MemoryFile()
    with stream.open(
        driver="GTiff", width=2, height=2, count=2, dtype="uint16",
        crs="EPSG:6933", transform=Affine(10, 0, 0, 0, -10, 20),
    ) as raster:
        raster.write(np.array([[2, 1], [0, 255]], dtype="uint16"), 1)
        raster.write(np.asarray(source_index, dtype="uint16"), 2)
    payload = stream.read()
    stream.close()
    return payload


def _archive(tmp_path, *, source_index=((1, 1), (0, 0)), selected_pixels=2,
             source_scene="S2A_43TGM_20240501_0_L2A", window_evidence=True,
             second_tile_without_window=False):
    archive_path = tmp_path / "source-lineage.zip"
    prefix = "AI-SU_OPEN_WATER/archive/open-s2-source-test/months/2024-05/"
    metadata_sha = "a" * 64
    reader_sha = "b" * 64
    scene = {
        "scene_id": "S2A_43TGM_20240501_0_L2A",
        "metadata_sha256": metadata_sha,
        "acquisition_datetime": "2024-05-01T05:00:00Z",
        "cloud_cover": 10.0,
    }
    catalogue = _signed({"scenes": [scene]})
    raster = _raster_bytes(source_index)
    tile_source = {
        "scene_id": source_scene,
        "metadata_sha256": metadata_sha,
        "acquisition_datetime": "2024-05-01T05:00:00Z",
        "source_index": 1,
        "selected_pixels": selected_pixels,
    }
    aggregate_source = {
        "scene_id": scene["scene_id"],
        "metadata_sha256": metadata_sha,
        "acquisition_datetime": scene["acquisition_datetime"],
        "selected_pixels": selected_pixels,
    }
    if window_evidence:
        tile_source.update({
            "reader_window_sha256": reader_sha,
            "reader_window_schema": "ai-su-resampled-reader-window/v1",
        })
        aggregate_source.update({
            "reader_window_schema": "ai-su-resampled-reader-window/v1",
            "reader_windows": [{"tile_id": "tile-1", "sha256": reader_sha}],
        })
    tile_entries = [("tile-1", raster, tile_source)]
    if second_tile_without_window:
        source_without_window = dict(tile_source)
        source_without_window.pop("reader_window_schema", None)
        source_without_window.pop("reader_window_sha256", None)
        tile_entries.append(("tile-2", raster, source_without_window))
        aggregate_source["selected_pixels"] *= 2
        aggregate_source["reader_windows"] = [{"tile_id": "tile-1", "sha256": reader_sha}]
    tile_docs = []
    plan_tiles = []
    target_mask_tiles = []
    for tile_id, tile_raster, source in tile_entries:
        tile_summary = {"tile_id": tile_id, "sources": [
            {**source, "selected_pixels": selected_pixels},
        ]}
        tile_doc = _signed({"summary": tile_summary,
                            "raster_sha256": hashlib.sha256(tile_raster).hexdigest()})
        tile_docs.append((tile_id, tile_doc, tile_raster))
        plan_tiles.append({
            "tile_id": tile_id, "width": 2, "height": 2,
            "crs": "EPSG:6933", "transform": [10, 0, 0, 0, -10, 20],
        })
        target_mask_tiles.append({"tile_id": tile_id})
    plan = {"grid": {"tiles": plan_tiles}}
    result_summary = {
        "target_mask_tiles": target_mask_tiles,
        "sources": [aggregate_source],
    }
    with zipfile.ZipFile(archive_path, "w") as bundle:
        bundle.writestr(prefix + "catalogue.json", json.dumps(catalogue))
        for tile_id, tile_doc, tile_raster in tile_docs:
            bundle.writestr(prefix + tile_id + ".json", json.dumps(tile_doc))
            bundle.writestr(prefix + tile_id + ".tif", tile_raster)
    return archive_path, plan, result_summary


def test_source_lineage_binds_pixel_indices_to_catalogue_and_reader_windows(tmp_path):
    path, plan, summary = _archive(tmp_path)
    with zipfile.ZipFile(path) as archive:
        result = audit_month_source_lineage(
            archive, "open-s2-source-test", "2024-05", plan, summary,
        )

    assert result == {
        "checked_tiles": 1,
        "checked_scene_month_links": 1,
        "selected_source_pixels": 2,
        "reader_window_links": 1,
        "reader_window_evidence": "PRESENT",
    }


def test_source_lineage_rejects_tile_pixel_count_that_differs_from_raster(tmp_path):
    path, plan, summary = _archive(tmp_path, selected_pixels=1)
    with zipfile.ZipFile(path) as archive:
        with pytest.raises(ValueError, match="SOURCE_LINEAGE_PIXEL_COUNT_MISMATCH"):
            audit_month_source_lineage(
                archive, "open-s2-source-test", "2024-05", plan, summary,
            )


def test_source_lineage_rejects_scene_not_in_the_month_catalogue(tmp_path):
    path, plan, summary = _archive(tmp_path, source_scene="S2B_UNKNOWN_SCENE")
    with zipfile.ZipFile(path) as archive:
        with pytest.raises(ValueError, match="SOURCE_LINEAGE_SCENE_NOT_IN_CATALOGUE"):
            audit_month_source_lineage(
                archive, "open-s2-source-test", "2024-05", plan, summary,
            )


def test_source_lineage_accepts_legacy_pixel_map_but_reports_no_window_fingerprint(tmp_path):
    path, plan, summary = _archive(tmp_path, window_evidence=False)
    with zipfile.ZipFile(path) as archive:
        result = audit_month_source_lineage(
            archive, "open-s2-source-test", "2024-05", plan, summary,
        )

    assert result["checked_tiles"] == 1
    assert result["reader_window_links"] == 0
    assert result["reader_window_evidence"] == "ABSENT"


def test_source_lineage_rejects_missing_reader_fingerprint_for_one_tile_of_a_scene(tmp_path):
    path, plan, summary = _archive(tmp_path, second_tile_without_window=True)
    with zipfile.ZipFile(path) as archive:
        with pytest.raises(ValueError, match="SOURCE_LINEAGE_READER_WINDOW_EVIDENCE_INCOMPLETE"):
            audit_month_source_lineage(
                archive, "open-s2-source-test", "2024-05", plan, summary,
            )
