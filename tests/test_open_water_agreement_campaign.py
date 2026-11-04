"""Campaign input and acquisition guards; no network requests in tests."""
import io
import json
from pathlib import Path

import pytest

from scripts.evaluate_open_water_agreement import (
    DownloadBudget, download_bounded, evaluate_campaign, validate_reference,
)
from scripts.compare_jrc_open_water import sha256


def manifest(tmp_path, month="2024-05"):
    path = tmp_path / "manifest.json"
    data = tmp_path / "reference.tif"
    data.write_bytes(b"synthetic-integrity-only")
    path.write_text(json.dumps({"schema": "jrc-monthly-reference/v1", "month": month,
        "files": [{"relative_path": data.name, "bytes": data.stat().st_size,
                   "sha256": sha256(data)}]}), encoding="utf-8")
    return path, data


def test_reference_wrong_month_rejected(tmp_path):
    path, _ = manifest(tmp_path)
    with pytest.raises(ValueError, match="MONTH"):
        validate_reference(path, "2024-02")


def test_reference_missing_file_rejected(tmp_path):
    path, data = manifest(tmp_path)
    data.unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        validate_reference(path, "2024-05")


def test_reference_modified_file_rejected(tmp_path):
    path, data = manifest(tmp_path)
    data.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="INTEGRITY"):
        validate_reference(path, "2024-05")


def test_campaign_missing_month_rejected_before_raster_work(tmp_path):
    path, _ = manifest(tmp_path)
    with pytest.raises(ValueError, match="MONTHS"):
        evaluate_campaign(tmp_path, {"2024-05": path})


def test_budget_never_allows_overspend():
    budget = DownloadBudget(total_limit=10, file_limit=8)
    budget.consume(7)
    with pytest.raises(ValueError, match="BUDGET"):
        budget.consume(4)
    assert budget.used == 7
    with pytest.raises(ValueError, match="FILE"):
        budget.check_file(9)


def test_short_or_oversized_stream_does_not_publish_target(tmp_path):
    for content in (b"12", b"123456"):
        target = tmp_path / (str(len(content)) + ".tif")
        with pytest.raises(ValueError):
            download_bounded(io.BytesIO(content), target, expected_size=4,
                             budget=DownloadBudget(total_limit=10, file_limit=5))
        assert not target.exists()
        assert not list(tmp_path.glob("*.partial"))


def test_bounded_stream_publishes_exact_content_and_counts_bytes(tmp_path):
    target = tmp_path / "result.tif"
    budget = DownloadBudget(total_limit=10, file_limit=5)
    download_bounded(io.BytesIO(b"1234"), target, expected_size=4, budget=budget)
    assert target.read_bytes() == b"1234"
    assert budget.used == 4


def test_incomplete_geographic_coverage_rejected(tmp_path):
    # Real raster comparison, not a stubbed successful comparison.
    from tests.test_jrc_open_water_comparison import inputs
    import rasterio
    from affine import Affine
    root, path = inputs(tmp_path)
    payload = json.loads(path.read_text())
    raster_path = path.parent / payload["files"][0]["relative_path"]
    with rasterio.open(raster_path, "r+") as raster:
        raster.transform = Affine.translation(100, 0) * raster.transform
    payload["files"][0]["sha256"] = sha256(raster_path)
    payload["files"][0]["bytes"] = raster_path.stat().st_size
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="COVERAGE"):
        from scripts.compare_jrc_open_water import compare_month
        compare_month(root, "2024-01", path)


def test_campaign_unknown_reference_exports_twelve_undefined_not_perfect_results(tmp_path):
    from backend.eo import archive_jobs as jobs
    from backend.eo.test_archive_analysis import Archive, create, reader
    from scripts.evaluate_open_water_agreement import MONTHS
    from tests.test_jrc_open_water_comparison import inputs
    # Reuse only the real reference raster setup; build all full-calendar jobs.
    _, reference = inputs(tmp_path / "fixture", reference_class=0)
    root = tmp_path / "seasonal"
    for scope in ("BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"):
        job = create(root, scope=scope, start="2024-02-01", end="2024-11-30")
        jobs.run_job(job, archive=Archive(), reader=reader)
    manifests = {}
    for month in MONTHS:
        payload = json.loads(reference.read_text())
        payload["month"] = month
        path = reference.parent / f"{month}.json"
        path.write_text(json.dumps(payload))
        manifests[month] = path
    output = tmp_path / "result"
    result = evaluate_campaign(root, manifests, output)
    assert len(result["rows"]) == 12
    assert all(row["comparison_status"] == "NO_JOINT_VALID_DATA" for row in result["rows"])
    assert all(row["metrics"]["iou"] is None for row in result["rows"])
    assert all(row["metrics"]["water_area_bias"] is None for row in result["rows"])
    assert all(row["metrics"]["joint_valid_fraction"] == 0 for row in result["rows"])
    import csv
    with (output / "campaign.csv").open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream))
    assert len(records) == 12
    assert all(row["iou"] == "" for row in records)
    assert all(row["water_area_bias"] == "" for row in records)
