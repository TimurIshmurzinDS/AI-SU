import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from scripts.audit_delta_temporal_masks import audit_temporal_mask_change


MONTHS = ("2024-03", "2025-03", "2026-03")
JOB = "open-s2-delta-test"
TILE = "tile-test"
GEOMETRY_SHA = "a" * 64
METHOD = "open-s2-ndwi-fixed-grid-v2-radiometry"


def _raster_bytes(classification, source_index, *, shift_grid=False):
    stream = MemoryFile()
    with stream.open(
        driver="GTiff", width=2, height=2, count=2, dtype="uint16", crs="EPSG:6933",
        transform=from_origin(30 if shift_grid else 0, 60, 30, 30),
    ) as dataset:
        dataset.write(np.asarray(classification, dtype="uint16"), 1)
        dataset.write(np.asarray(source_index, dtype="uint16"), 2)
        dataset.set_band_description(1, "classification: 0 unknown; 1 dry; 2 water; 255 outside")
        dataset.set_band_description(2, "source index into deterministic monthly scene order")
    payload = stream.read()
    stream.close()
    return payload


def _archive(tmp_path: Path, *, change_grid_month=None):
    classifications = {
        "2024-03": [[2, 1], [1, 0]],
        "2025-03": [[2, 2], [1, 0]],
        "2026-03": [[2, 1], [1, 0]],
    }
    scenes = {"2024-03": "scene-2024", "2025-03": "scene-2025", "2026-03": "scene-2026"}
    scene_dates = {"2024-03": "2024-03-18", "2025-03": "2025-03-18", "2026-03": "2026-03-18"}
    archive_path = tmp_path / "delta-masks.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        plan = {"grid": {"tile_count": 1, "method_version": METHOD},
                "provenance": {"geometry_sha256": GEOMETRY_SHA}}
        plan_bytes = json.dumps(plan).encode()
        archive.writestr(f"archive/{JOB}/plan.json", plan_bytes)
        for month in MONTHS:
            prefix = f"archive/{JOB}/months/{month}/"
            class_values = classifications[month]
            source_values = [[1, 1], [1, 0]]
            raster = _raster_bytes(class_values, source_values,
                                   shift_grid=month == change_grid_month)
            tile_summary = {
                "tile_id": TILE,
                "method_version": METHOD,
                "water_pixels": sum(value == 2 for row in class_values for value in row),
                "sources": [{"source_index": 1, "scene_id": scenes[month], "selected_pixels": 3,
                             "acquisition_datetime": scene_dates[month] + "T00:00:00Z"}],
            }
            archive.writestr(prefix + f"{TILE}.tif", raster)
            archive.writestr(prefix + f"{TILE}.json", json.dumps({"summary": tile_summary}))
            archive.writestr(prefix + "result.json", json.dumps({
                "job_id": JOB,
                "month": month,
                "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
                "summary": {
                    "month": month,
                    "method_version": METHOD,
                    "geometry_sha256": GEOMETRY_SHA,
                    "state": "COMPLETE",
                    "completed_tiles": 1,
                    "missing_tiles": 0,
                    "water_pixels": tile_summary["water_pixels"],
                    "inside_pixels": 4,
                    "unknown_pixels": 1,
                    "valid_pixels": 3,
                    "valid_pixel_fraction": 0.75,
                    "observed_acquisition_days": [scene_dates[month]],
                },
            }))
    return archive_path


def test_temporal_audit_counts_same_grid_water_change_and_source_pixels(tmp_path):
    archive = _archive(tmp_path)

    result = audit_temporal_mask_change(archive, JOB, MONTHS)

    assert result["tile_count"] == 1
    assert result["common_valid_pixels"] == 3
    assert result["water_pixels"] == {"2024-03": 1, "2025-03": 2, "2026-03": 1}
    assert result["water_in_all_three"] == 1
    assert result["water_2025_dry_2024_and_2026"] == 1
    assert result["water_2025_unknown_in_either_comparator"] == 0
    assert result["water_pixels_by_source"]["2025-03"] == [{
        "scene_id": "scene-2025", "water_pixels": 2, "selected_pixels": 3,
        "water_share_percent": 66.666667,
    }]
    assert result["water_pixels_by_acquisition_date"]["2025-03"] == [{
        "date": "2025-03-18", "water_pixels": 2, "selected_pixels": 3,
        "water_share_percent": 66.666667,
    }]
    assert result["scientific_interpretation"] == "SPATIAL_CHANGE_NOT_ACCURACY_OR_CAUSAL_EVIDENCE"


def test_temporal_audit_rejects_comparison_when_grids_differ(tmp_path):
    archive = _archive(tmp_path, change_grid_month="2025-03")

    with pytest.raises(ValueError, match="TEMPORAL_MASK_GRID_MISMATCH"):
        audit_temporal_mask_change(archive, JOB, MONTHS)
