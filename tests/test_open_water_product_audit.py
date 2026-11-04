import json

import pytest

from backend.eo import archive_jobs as jobs
from backend.eo.test_full_extent import plan_for_square
from backend.eo.test_archive_jobs import Archive, reader
from scripts.audit_open_water_products import audit_archive, main


def published_job(root, pixel_reader=reader):
    path = jobs.create_job(root, geometry=plan_for_square(120), start="2024-01-01", end="2024-02-29",
                           provenance={"source": "local real-raster fixture", "scope": "TEST_ANALYTICAL_ZONE"},
                           resolution_m=30, tile_pixels=2)
    jobs.run_job(path, archive=Archive(), reader=pixel_reader)
    return path


def test_vector_audit_recomputes_all_real_raster_months(tmp_path):
    published_job(tmp_path)
    result = audit_archive(tmp_path)
    assert result["verification_state"] == "PASS"
    assert result["temporal_state"] == "COMPLETE"
    assert result["expected_months"] == 2
    assert len(result["checks"]) == 2
    assert all(row["vector_area_km2"] == pytest.approx(.0144) for row in result["checks"])
    assert result["scientific_validation"] == "COMPUTED_UNVALIDATED"


def test_audit_independently_recomputes_unknown_area_and_coverage(tmp_path):
    def cloudy_reader(source, tile):
        pixels = reader(source, tile)
        pixels["scl"][:, 0] = 9  # Half the AOI remains unknown, never dry.
        return pixels

    published_job(tmp_path, cloudy_reader)
    result = audit_archive(tmp_path)
    for row in result["checks"]:
        assert row["vector_area_km2"] == pytest.approx(.0072)
        assert row["vector_unknown_area_km2"] == pytest.approx(.0072)
        assert row["vector_upper_area_km2"] == pytest.approx(.0144)
        assert row["vector_valid_fraction"] == pytest.approx(.5)


@pytest.mark.parametrize("field", ["water_area_upper_km2", "unknown_area_km2", "valid_pixel_fraction"])
def test_audit_rejects_wrong_published_uncertainty_even_with_valid_checksums(tmp_path, field):
    path = published_job(tmp_path)
    result = jobs._load(path / "result.json")
    result["monthly"][0][field] = .75
    jobs._atomic_json(path / "result.json", result)
    jobs._publish_verified_result(path)
    with pytest.raises(ValueError, match="VECTOR_AREA_MISMATCH"):
        audit_archive(tmp_path)


def test_unknown_area_audit_rejects_tampered_classification_checkpoint(tmp_path):
    path = published_job(tmp_path)
    target = next(p for p in (path / "months" / "2024-01").glob("*.tif") if not p.name.endswith(".target.tif"))
    with target.open("ab") as stream:
        stream.write(b"tampered source classification")
    with pytest.raises(ValueError, match="CLASSIFICATION_CHECKSUM_MISMATCH"):
        audit_archive(tmp_path)


def test_outside_class_cannot_hide_unknown_pixels_inside_the_aoi(tmp_path):
    import numpy as np
    import rasterio

    def cloudy_reader(source, tile):
        pixels = reader(source, tile)
        pixels["scl"][:, 0] = 9
        return pixels

    path = published_job(tmp_path, cloudy_reader)
    for month in ("2024-01", "2024-02"):
        folder = path / "months" / month
        for target in folder.glob("*.tif"):
            if target.name.endswith(".target.tif"):
                continue
            with rasterio.open(target, "r+") as raster:
                values = raster.read(1)
                raster.write(np.where(values == 0, 255, values).astype("uint16"), 1)
            checkpoint = jobs._load(target.with_suffix(".json"))
            checkpoint["raster_sha256"] = jobs._sha(target)
            jobs._atomic_json(target.with_suffix(".json"), checkpoint)
        document = jobs._load(folder / "result.json")
        summary = document["summary"]
        summary.update(unknown_area_km2=0., valid_pixel_fraction=1.,
                       water_area_upper_km2=summary["water_area_lower_km2"])
        jobs._atomic_json(folder / "result.json", document)
    result = jobs._load(path / "result.json")
    for summary in result["monthly"]:
        summary.update(unknown_area_km2=0., valid_pixel_fraction=1.,
                       water_area_upper_km2=summary["water_area_lower_km2"])
    jobs._atomic_json(path / "result.json", result)
    jobs._publish_verified_result(path)
    with pytest.raises(ValueError, match="OUTSIDE_CLASS_INTERSECTS_AOI"):
        audit_archive(tmp_path)


def test_vector_audit_detects_wrong_area_even_with_valid_product_checksums(tmp_path):
    path = published_job(tmp_path)
    target = path / "months" / "2024-01" / "result.json"
    document = json.loads(target.read_text())
    document["summary"]["water_area_lower_km2"] += 1
    document.pop("_sha256")
    jobs._atomic_json(target, document)
    with pytest.raises(ValueError, match="VECTOR_AREA_MISMATCH"):
        audit_archive(tmp_path)


def test_live_archive_audit_does_not_describe_missing_months_as_complete(tmp_path):
    path = published_job(tmp_path)
    # Simulate an uncompleted temporal job without touching its valid January evidence.
    (path / "months" / "2024-02" / "result.json").unlink()
    (path / "publication.json").unlink()
    (path / "result.json").unlink()
    result = audit_archive(tmp_path)
    assert result["verification_state"] == "PASS"
    assert result["temporal_state"] == "PARTIAL"
    assert len(result["checks"]) == 1
    assert result["missing_months"] == [{"job_id": path.name, "month": "2024-02"}]


def test_vector_audit_rejects_changed_target_mask(tmp_path):
    path = published_job(tmp_path)
    target = next((path / "months" / "2024-01").glob("*.target.tif"))
    with target.open("ab") as stream:
        stream.write(b"tampered")
    with pytest.raises(ValueError, match="MASK_CHECKSUM_MISMATCH"):
        audit_archive(tmp_path)


@pytest.mark.parametrize("partial,allow_incomplete,exit_code", [(False, False, 0), (True, False, 2), (True, True, 0)])
def test_cli_requires_explicit_acceptance_of_incomplete_temporal_coverage(
    tmp_path, monkeypatch, partial, allow_incomplete, exit_code,
):
    root = tmp_path / "archive"
    path = published_job(root)
    if partial:
        (path / "months" / "2024-02" / "result.json").unlink()
        (path / "publication.json").unlink()
        (path / "result.json").unlink()
    output = tmp_path / "audit.json"
    args = ["audit", "--archive-root", str(root), "--output", str(output)]
    if allow_incomplete:
        args.append("--allow-incomplete")
    monkeypatch.setattr("sys.argv", args)
    assert main() == exit_code
    result = json.loads(output.read_text())
    assert result["temporal_state"] == ("PARTIAL" if partial else "COMPLETE")


def test_audit_checks_the_final_published_area_used_by_the_ui(tmp_path):
    path = published_job(tmp_path)
    result = jobs._load(path / "result.json")
    result["monthly"][0]["water_area_lower_km2"] += 1
    result["monthly"][0]["water_area_km2"] += 1
    jobs._atomic_json(path / "result.json", result)
    jobs._publish_verified_result(path)
    with pytest.raises(ValueError, match="VECTOR_AREA_MISMATCH"):
        audit_archive(tmp_path)


def test_audit_rejects_fractional_mask_classes_even_when_the_area_would_match(tmp_path):
    import numpy as np
    import rasterio

    def dry_reader(source, tile):
        pixels = reader(source, tile)
        pixels["green"], pixels["nir"] = pixels["nir"], pixels["green"]
        pixels["scl"][:] = 4
        return pixels

    path = published_job(tmp_path, dry_reader)
    (path / "publication.json").unlink()
    (path / "result.json").unlink()
    document_path = path / "months" / "2024-01" / "result.json"
    document = jobs._load(document_path)
    entry = document["summary"]["target_mask_tiles"][0]
    target = path / entry["relative_path"]
    with rasterio.open(target) as raster:
        profile = raster.profile
    profile.update(dtype="float32")
    with rasterio.open(target, "w", **profile) as raster:
        raster.write(np.full((raster.height, raster.width), .5, dtype="float32"), 1)
    entry["sha256"] = jobs._sha(target)
    jobs._atomic_json(document_path, document)
    with pytest.raises(ValueError, match="MASK_(FORMAT|CLASS)_INVALID"):
        audit_archive(tmp_path)


def test_audit_does_not_ignore_a_corrupt_final_publication_pointer(tmp_path):
    path = published_job(tmp_path)
    (path / "publication.json").write_text("{}")
    with pytest.raises(ValueError):
        audit_archive(tmp_path)


def test_audit_rejects_an_unsupported_projection_instead_of_reporting_square_degrees_as_km2(tmp_path):
    path = published_job(tmp_path)
    plan = jobs._load(path / "plan.json")
    plan["grid"]["crs"] = "EPSG:4326"
    jobs._atomic_json(path / "plan.json", plan)
    with pytest.raises(ValueError, match="UNSUPPORTED_EQUAL_AREA_GRID"):
        audit_archive(tmp_path)
