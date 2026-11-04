"""Real-raster contract tests; synthetic inputs are never ministry evidence."""
import hashlib
import importlib
import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_bounds
from shapely.geometry import shape

from backend.eo import archive_jobs as jobs
from backend.eo.test_archive_analysis import Archive, create, reader
from backend.eo.test_full_extent import plan_for_square


def inputs(tmp_path, reference_class=2, start="2024-01-01", pixels=reader):
    root = tmp_path / "archive"
    for scope in ("BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"):
        job = create(root, scope=scope, start=start, end="2024-01-31")
        jobs.run_job(job, archive=Archive(), reader=pixels)
    folder = tmp_path / "reference"
    folder.mkdir()
    raster = folder / "reference.tif"
    west, south, east, north = shape(plan_for_square(120)).buffer(.01).bounds
    with rasterio.open(raster, "w", driver="GTiff", width=16, height=16,
                       count=1, dtype="uint8", crs="EPSG:4326",
                       transform=from_bounds(west, south, east, north, 16, 16)) as dst:
        dst.write(np.full((16, 16), reference_class, dtype="uint8"), 1)
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps({
        "schema": "jrc-monthly-reference/v1", "month": "2024-01",
        "files": [{"relative_path": raster.name, "bytes": raster.stat().st_size,
                   "sha256": hashlib.sha256(raster.read_bytes()).hexdigest(),
                   "source_url": "https://example.invalid/synthetic-test-only.tif"}],
    }), encoding="utf-8")
    return root, manifest


def compare(root, manifest):
    module = importlib.import_module("scripts.compare_jrc_open_water")
    return module.compare_month(root, "2024-01", manifest)


def test_full_water_agreement_uses_equal_area_aoi_not_reference_rectangle(tmp_path):
    root, manifest = inputs(tmp_path)
    result = compare(root, manifest)
    assert len(result["scopes"]) == 3
    for row in result["scopes"]:
        assert row["aoi_area_km2"] == pytest.approx(.0144)
        assert row["joint_valid_area_km2"] == pytest.approx(.0144)
        assert row["agreement_fraction"] == pytest.approx(1)
        assert row["water_iou"] == pytest.approx(1)
        assert row["water_dice"] == pytest.approx(1)
    assert result["ground_truth"] is False


def test_dry_reference_counts_disagreement_not_missing_data(tmp_path):
    root, manifest = inputs(tmp_path, reference_class=1)
    row = compare(root, manifest)["scopes"][0]
    assert row["joint_valid_area_km2"] == pytest.approx(.0144)
    assert row["agreement_fraction"] == 0
    assert row["water_iou"] == 0
    assert row["water_dice"] == 0
    assert row["area_matrix_km2"][2][1] == pytest.approx(.0144)


def test_unknown_reference_is_not_dry_or_perfect_agreement(tmp_path):
    root, manifest = inputs(tmp_path, reference_class=0)
    row = compare(root, manifest)["scopes"][0]
    assert row["joint_valid_area_km2"] == 0
    assert row["agreement_fraction"] is None
    assert row["water_iou"] is None
    assert row["water_dice"] is None
    assert row["area_matrix_km2"][2][0] == pytest.approx(.0144)


def test_sentinel_unknown_is_excluded_from_common_support(tmp_path):
    def unknown(_source, tile):
        values = reader(_source, tile)
        values["valid"][:] = False
        return values
    root, manifest = inputs(tmp_path, pixels=unknown)
    row = compare(root, manifest)["scopes"][0]
    assert row["joint_valid_area_km2"] == 0
    assert row["sentinel_valid_fraction"] == 0
    assert row["jrc_valid_fraction"] == pytest.approx(1)
    assert row["agreement_fraction"] is None


def test_modified_reference_rejected_before_comparison(tmp_path):
    root, manifest = inputs(tmp_path)
    with (manifest.parent / "reference.tif").open("ab") as stream:
        stream.write(b"tampered")
    with pytest.raises(ValueError, match="REFERENCE_INTEGRITY"):
        compare(root, manifest)


def test_different_month_reference_rejected(tmp_path):
    root, manifest = inputs(tmp_path)
    document = json.loads(manifest.read_text())
    document["month"] = "2024-02"
    manifest.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="REFERENCE_MONTH"):
        compare(root, manifest)


def test_partial_calendar_month_rejected(tmp_path):
    root, manifest = inputs(tmp_path, start="2024-01-15")
    with pytest.raises(ValueError, match="FULL_CALENDAR"):
        compare(root, manifest)


def test_conflicting_reference_overlap_is_not_order_dependent(tmp_path):
    root, manifest = inputs(tmp_path)
    document = json.loads(manifest.read_text())
    first = manifest.parent / "reference.tif"
    second = manifest.parent / "conflict.tif"
    with rasterio.open(first) as source:
        profile = source.profile
    with rasterio.open(second, "w", **profile) as target:
        target.write(np.ones((16, 16), dtype="uint8"), 1)
    document["files"].append({"relative_path": second.name, "bytes": second.stat().st_size,
                              "sha256": hashlib.sha256(second.read_bytes()).hexdigest()})
    manifest.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="REFERENCE_OVERLAP_CONFLICT"):
        compare(root, manifest)


def test_adjacent_reference_tiles_cover_aoi_without_erasing_previous_tile(tmp_path):
    root, manifest = inputs(tmp_path)
    west, south, east, north = shape(plan_for_square(120)).buffer(.01).bounds
    middle = (west + east) / 2
    document = json.loads(manifest.read_text())
    document["files"] = []
    for name, left, right in (("left.tif", west, middle), ("right.tif", middle, east)):
        path = manifest.parent / name
        with rasterio.open(path, "w", driver="GTiff", width=16, height=16, count=1,
                           dtype="uint8", crs="EPSG:4326",
                           transform=from_bounds(left, south, right, north, 16, 16)) as target:
            target.write(np.full((16, 16), 2, dtype="uint8"), 1)
        document["files"].append({"relative_path": name, "bytes": path.stat().st_size,
                                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest.write_text(json.dumps(document))
    row = compare(root, manifest)["scopes"][0]
    assert row["joint_valid_area_km2"] == pytest.approx(.0144)
    assert row["agreement_fraction"] == 1


def test_reference_geographic_extent_must_cover_whole_aoi(tmp_path):
    root, manifest = inputs(tmp_path)
    raster = manifest.parent / "reference.tif"
    with rasterio.open(raster, "r+") as target:
        target.transform = from_bounds(-.01, -.01, .01, .01, 16, 16)
    document = json.loads(manifest.read_text())
    document["files"][0].update(bytes=raster.stat().st_size,
                               sha256=hashlib.sha256(raster.read_bytes()).hexdigest())
    manifest.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="REFERENCE_AOI_COVERAGE_INCOMPLETE"):
        compare(root, manifest)
