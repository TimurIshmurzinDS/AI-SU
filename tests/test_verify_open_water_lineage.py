import hashlib
import json
import zipfile
from pathlib import Path

from scripts.verify_open_water_lineage import summarize_series_coverage, verify_lineage


def test_coverage_summary_keeps_partial_months_and_reports_valid_pixel_range():
    summary = summarize_series_coverage({
        "series_id": "series-a",
        "object_scope": "BALKHASH_LAKE",
        "monthly": [
            {"quality_state": "COMPLETE", "comparative_eligible": True},
            {"quality_state": "PARTIAL", "comparative_eligible": False},
            {"quality_state": "PARTIAL_CATALOGUE", "comparative_eligible": False},
        ],
        "observations": [
            {"valid_pixel_fraction": 0.25},
            {"valid_pixel_fraction": 0.50},
            {"valid_pixel_fraction": 1.0},
            {"valid_pixel_fraction": None},
        ],
    })

    assert summary == {
        "series_id": "series-a",
        "object_scope": "BALKHASH_LAKE",
        "monthly_rows": 3,
        "comparative_eligible_months": 1,
        "quality_states": {"COMPLETE": 1, "PARTIAL": 1, "PARTIAL_CATALOGUE": 1},
        "valid_pixel_fraction": {
            "n": 3,
            "missing": 1,
            "min": 0.25,
            "median": 0.5,
            "max": 1.0,
        },
    }


def _bundle(tmp_path: Path, *, report_area=12.5, result_area=12.5):
    job = "open-s2-test-job"
    prefix = "AI-SU_OPEN_WATER/"
    plan = {
        "_sha256": "plan-sha",
        "grid": {
            "tile_count": 2,
            "method_version": "open-s2-ndwi-fixed-grid-v2-radiometry",
        },
    }
    plan_bytes = json.dumps(plan).encode()
    result = {
        "_sha256": "result-sha",
        "job_id": job,
        "month": "2024-05",
        "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
        "schema": "open-archive-month-result/v1",
        "summary": {
            "month": "2024-05",
            "method_version": "open-s2-ndwi-fixed-grid-v2-radiometry",
            "state": "COMPLETE",
            "catalogue_state": "COMPLETE",
            "water_area_km2": result_area,
            "water_area_lower_km2": 12.0,
            "water_area_upper_km2": 13.0,
            "completed_tiles": 2,
            "missing_tiles": 0,
        },
    }
    audit = {
        "verification_state": "PASS",
        "temporal_state": "COMPLETE",
        "expected_months": 1,
        "checked_months": 1,
        "missing_months": [],
        "checks": [{"status": "PASS"}],
    }
    report = [{
        "series": [{
            "job_id": job,
            "method_version": "open-s2-ndwi-fixed-grid-v2-radiometry",
            "monthly": [{
                "month": "2024-05",
                "area_km2": report_area,
                "area_lower_km2": 12.0,
                "area_upper_km2": 13.0,
                "quality_state": "COMPLETE",
                "comparative_eligible": True,
                "full_calendar_month": True,
            }],
        }],
    }]

    members = {
        f"{prefix}archive/{job}/plan.json": plan_bytes,
        f"{prefix}archive/{job}/months/2024-05/result.json": json.dumps(result).encode(),
        f"{prefix}archive/numerical-audit.json": json.dumps(audit).encode(),
        f"{prefix}payload.txt": b"proof",
    }
    addon_manifest = {
        "expected_months": 1,
        "method_version": "open-s2-ndwi-fixed-grid-v2-radiometry",
        "scientific_validation": "COMPUTED_UNVALIDATED",
        "files": {
            name.removeprefix(prefix): {
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
            for name, payload in members.items()
        },
    }
    zip_path = tmp_path / "open-water.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
        archive.writestr(prefix + "addon-manifest.json", json.dumps(addon_manifest).encode())
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sidecar = tmp_path / "open-water.zip.sha256"
    sidecar.write_text(f"{digest}  open-water.zip\n", encoding="ascii")
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    return report_path, zip_path, sidecar


def test_verifier_passes_only_when_report_archive_manifest_and_tiles_agree(tmp_path):
    report, archive, sidecar = _bundle(tmp_path)

    result = verify_lineage(report, archive, sidecar)

    assert result["status"] == "PASS"
    assert result["checked_months"] == 1
    assert result["matched_areas"] == 1
    assert result["verified_payload_files"] == 4


def test_verifier_fails_when_report_area_differs_from_archived_month(tmp_path):
    report, archive, sidecar = _bundle(tmp_path, report_area=13.5)

    result = verify_lineage(report, archive, sidecar)

    assert result["status"] == "FAIL"
    assert "REPORT_ARCHIVE_VALUE_MISMATCH" in {failure["code"] for failure in result["failures"]}


def test_verifier_fails_when_payload_hash_differs_from_manifest(tmp_path):
    report, archive, sidecar = _bundle(tmp_path)
    revised = tmp_path / "tampered.zip"
    with zipfile.ZipFile(archive) as original, zipfile.ZipFile(revised, "w") as bundle:
        for item in original.infolist():
            content = original.read(item.filename)
            if item.filename == "AI-SU_OPEN_WATER/payload.txt":
                content = b"tampered"
            bundle.writestr(item, content)
    revised.replace(archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    sidecar.write_text(f"{digest}  open-water.zip\n", encoding="ascii")

    result = verify_lineage(report, archive, sidecar)

    assert result["status"] == "FAIL"
    assert "PAYLOAD_SIZE_MISMATCH" in {failure["code"] for failure in result["failures"]}


def test_verifier_rejects_partial_quality_month_marked_comparative(tmp_path):
    report, archive, sidecar = _bundle(tmp_path)
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload[0]["series"][0]["monthly"][0]["quality_state"] = "PARTIAL"
    report.write_text(json.dumps(payload), encoding="utf-8")

    result = verify_lineage(report, archive, sidecar)

    assert result["status"] == "FAIL"
    assert "INVALID_COMPARATIVE_ELIGIBILITY" in {failure["code"] for failure in result["failures"]}
