import csv
import json
import pytest

import numpy as np
import rasterio
from affine import Affine
from pyproj import Transformer
from shapely.geometry import shape

from backend.eo import archive_jobs as jobs
from backend.eo.test_archive_analysis import create, frozen_reader, reader
from backend.eo.test_full_extent import scene
from scripts.prepare_open_water_accuracy_pilot import prepare_pilot
from scripts.render_open_water_reference_chips import _reference_rasterio_env, render_pilot_imagery


def test_reference_chip_gdal_cache_setting_is_64_megabytes():
    from rasterio._env import get_gdal_config
    with _reference_rasterio_env():
        assert int(get_gdal_config("GDAL_CACHEMAX")) == 64_000_000


def _write_cog_fixture(path, value, center_x, center_y):
    transform = Affine(10, 0, center_x - 1280, 0, -10, center_y + 1280)
    with rasterio.open(path, "w", driver="GTiff", width=256, height=256, count=1,
                       dtype="uint16", crs="EPSG:32643", transform=transform,
                       nodata=0) as dataset:
        dataset.write(np.full((256, 256), value, dtype="uint16"), 1)


def test_reference_chips_use_scene_acquisition_and_keep_classifier_answers_blind(tmp_path):
    archive_root = tmp_path / "archive"
    job = create(archive_root, scope="ILI_DELTA", start="2024-05-01", end="2024-05-31")
    plan = jobs._load(job / "plan.json")
    tile = plan["grid"]["tiles"][0]
    x6933, y6933 = shape(tile["geometry_projected"]).centroid.coords[0]
    projected = Transformer.from_crs("EPSG:6933", "EPSG:32643", always_xy=True)
    center_x, center_y = projected.transform(x6933 + 60, y6933 + 60)
    assets = {}
    for band, value in (("red", 1200), ("green", 2200), ("blue", 3200)):
        path = tmp_path / f"{band}.tif"
        _write_cog_fixture(path, value, center_x, center_y)
        assets[band] = {"href": str(path), "raster:bands": [{"scale": 0.0001,
                                                            "offset": 0,
                                                            "nodata": 0}]}

    class FixtureArchive:
        def discover(self, _geometry, start, _end, **_kwargs):
            item = scene("dated-reference-scene")
            item["acquisition_datetime"] = start + "T06:00:00Z"
            item["assets"] = assets
            return {"state": "COMPLETE", "scenes": [item], "rejected": [],
                    "requires_credentials": False}

    jobs.run_job(job, archive=FixtureArchive(), reader=reader)
    pilot = tmp_path / "pilot"
    prepare_pilot(job, pilot)
    output = tmp_path / "blind-imagery"
    result = render_pilot_imagery(job, pilot, output)

    assert result["status"] == "READY_FOR_INDEPENDENT_INTERPRETATION"
    assert result["chip_count"] == 30
    with (output / "internal" / "imagery-index.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 30
    assert {row["scene_id"] for row in rows} == {"dated-reference-scene"}
    assert {row["acquisition_datetime"] for row in rows} == {"2024-05-01T06:00:00Z"}
    assert all(row["source_state"] == "EXACT_COMPOSITE_INPUT_SCENE" for row in rows)
    assert all("class" not in key.lower() and "stratum" not in key.lower()
               for key in rows[0])
    reviewer_sheet = (output / "reviewer_package" / "labeler-sheet.csv").read_text(encoding="utf-8-sig")
    reviewer_readme = (output / "reviewer_package" / "README_RU.md").read_text(encoding="utf-8")
    assert "REFERENCE_ONLY_FALLBACK_SCENE" not in reviewer_sheet + reviewer_readme
    assert "image_source_state" not in reviewer_sheet + reviewer_readme
    assert "ndwi" not in (output / "internal" / "imagery-index.csv").read_text(encoding="utf-8-sig").lower()
    labeler_rows = list(csv.DictReader(reviewer_sheet.splitlines()))
    assert len(labeler_rows) == 30
    assert {row["image_file"].split("/")[-1] for row in labeler_rows} == {
        row["image_file"].split("/")[-1] for row in rows
    }
    assert all(not row["reference_label"] and not row["source_id"] and not row["reference_date"]
               for row in labeler_rows)
    from PIL import Image
    with Image.open(output / rows[0]["image_file"]) as chip:
        assert chip.size == (488, 488)
        pixels = np.asarray(chip)
        assert pixels.shape == (488, 488, 3)
        assert tuple(pixels[80, 80]) == (168, 221, 255)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["scientific_validation"] == "COMPUTED_UNVALIDATED"


def test_unknown_samples_get_deterministic_reference_only_scene_without_leaking_state(tmp_path):
    archive_root = tmp_path / "archive"
    job = create(archive_root, scope="ILI_DELTA", start="2024-05-01", end="2024-05-31")
    plan = jobs._load(job / "plan.json")
    tile = plan["grid"]["tiles"][0]
    x6933, y6933 = shape(tile["geometry_projected"]).centroid.coords[0]
    center_x, center_y = Transformer.from_crs("EPSG:6933", "EPSG:32643", always_xy=True).transform(
        x6933 + 60, y6933 + 60)
    assets = {}
    for band, value in (("red", 1200), ("green", 2200), ("blue", 3200)):
        path = tmp_path / f"{band}.tif"
        _write_cog_fixture(path, value, center_x, center_y)
        assets[band] = {"href": str(path), "raster:bands": [{"scale": .0001, "offset": 0, "nodata": 0}]}

    class FrozenArchive:
        def discover(self, _geometry, start, _end, **_kwargs):
            selected = scene("frozen-scene", cloud=40)
            selected["acquisition_datetime"] = start + "T06:00:00Z"
            selected["assets"] = assets
            cleaner = scene("clearer-fallback-scene", cloud=5)
            cleaner["acquisition_datetime"] = start + "T12:00:00Z"
            cleaner["assets"] = assets
            return {"state": "COMPLETE", "scenes": [selected, cleaner], "rejected": [],
                    "requires_credentials": False}

    jobs.run_job(job, archive=FrozenArchive(), reader=frozen_reader)
    pilot = tmp_path / "pilot"
    prepare_pilot(job, pilot)
    output = tmp_path / "fallback-imagery"
    result = render_pilot_imagery(job, pilot, output)

    assert result["chip_count"] == 30
    with (output / "internal" / "imagery-index.csv").open(encoding="utf-8-sig", newline="") as stream:
        internal_rows = list(csv.DictReader(stream))
    assert {row["source_state"] for row in internal_rows} == {"REFERENCE_ONLY_FALLBACK_SCENE"}
    assert {row["scene_id"] for row in internal_rows} == {"clearer-fallback-scene"}
    assert {row["acquisition_datetime"] for row in internal_rows} == {"2024-05-01T12:00:00Z"}
    reviewer_sheet = (output / "reviewer_package" / "labeler-sheet.csv").read_text(encoding="utf-8-sig")
    reviewer_readme = (output / "reviewer_package" / "README_RU.md").read_text(encoding="utf-8")
    reviewer_rows = list(csv.DictReader(reviewer_sheet.splitlines()))
    assert len(reviewer_rows) == 30
    assert {row["image_scene_id"] for row in reviewer_rows} == {"clearer-fallback-scene"}
    assert {row["image_acquisition_datetime"] for row in reviewer_rows} == {"2024-05-01T12:00:00Z"}
    assert "REFERENCE_ONLY_FALLBACK_SCENE" not in reviewer_sheet + reviewer_readme
    assert "image_source_state" not in reviewer_sheet + reviewer_readme


def test_reference_chip_budget_rejects_before_writing_an_oversized_chip(tmp_path):
    from scripts.render_open_water_reference_chips import MAX_TOTAL_BYTES
    archive_root = tmp_path / "archive"
    job = create(archive_root, scope="ILI_DELTA", start="2024-05-01", end="2024-05-31")
    plan = jobs._load(job / "plan.json")
    tile = plan["grid"]["tiles"][0]
    x6933, y6933 = shape(tile["geometry_projected"]).centroid.coords[0]
    center_x, center_y = Transformer.from_crs("EPSG:6933", "EPSG:32643", always_xy=True).transform(
        x6933 + 60, y6933 + 60)
    assets = {}
    for band, value in (("red", 1200), ("green", 2200), ("blue", 3200)):
        path = tmp_path / f"{band}.tif"
        _write_cog_fixture(path, value, center_x, center_y)
        assets[band] = {"href": str(path), "raster:bands": [{"scale": .0001, "offset": 0, "nodata": 0}]}

    class FixtureArchive:
        def discover(self, _geometry, start, _end, **_kwargs):
            item = scene("dated-reference-scene")
            item["acquisition_datetime"] = start + "T06:00:00Z"
            item["assets"] = assets
            return {"state": "COMPLETE", "scenes": [item], "rejected": [], "requires_credentials": False}

    jobs.run_job(job, archive=FixtureArchive(), reader=reader)
    pilot = tmp_path / "pilot"
    prepare_pilot(job, pilot)
    output = tmp_path / "over-budget"
    with pytest.raises(ValueError, match="BUDGET"):
        render_pilot_imagery(job, pilot, output, max_total_bytes=1)
    assert list((output / "images").glob("*.png")) == []
