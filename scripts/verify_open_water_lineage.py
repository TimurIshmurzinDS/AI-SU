"""Verify report-to-month lineage and integrity for an open-water ZIP add-on."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import statistics
import sys
import zipfile


PREFIX = "AI-SU_OPEN_WATER/"
ADDON_MANIFEST = PREFIX + "addon-manifest.json"
NUMERICAL_AUDIT = PREFIX + "archive/numerical-audit.json"
AREA_FIELDS = (
    ("water_area_km2", "area_km2"),
    ("water_area_lower_km2", "area_lower_km2"),
    ("water_area_upper_km2", "area_upper_km2"),
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _fail(failures: list[dict], code: str, detail: str = "") -> None:
    failures.append({"code": code, **({"detail": detail} if detail else {})})


def _json_member(archive: zipfile.ZipFile, name: str):
    try:
        return json.loads(archive.read(name))
    except (KeyError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"INVALID_JSON_MEMBER:{name}") from exc


def _report_objects(payload) -> list[dict]:
    reports = payload if isinstance(payload, list) else [payload]
    if not reports or any(not isinstance(item, dict) for item in reports):
        raise ValueError("REPORT_SCHEMA_INVALID")
    return reports


def summarize_series_coverage(series: dict) -> dict:
    """Summarize reported quality and observed-pixel coverage without filling gaps."""
    monthly = series.get("monthly", [])
    if not isinstance(monthly, list):
        monthly = []
    observations = series.get("observations", [])
    if not isinstance(observations, list):
        observations = []

    quality_states: dict[str, int] = {}
    for row in monthly:
        if not isinstance(row, dict):
            continue
        state = row.get("quality_state")
        key = state if isinstance(state, str) and state else "UNKNOWN"
        quality_states[key] = quality_states.get(key, 0) + 1

    valid_fractions: list[float] = []
    for row in observations:
        if not isinstance(row, dict):
            continue
        value = row.get("valid_pixel_fraction")
        if isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and 0 <= number <= 1:
            valid_fractions.append(number)

    valid_stats = None
    if valid_fractions:
        valid_stats = {
            "n": len(valid_fractions),
            "missing": max(0, len(observations) - len(valid_fractions)),
            "min": round(min(valid_fractions), 6),
            "median": round(statistics.median(valid_fractions), 6),
            "max": round(max(valid_fractions), 6),
        }
    else:
        valid_stats = {"n": 0, "missing": len(observations), "min": None,
                       "median": None, "max": None}

    return {
        "series_id": series.get("series_id"),
        "object_scope": series.get("object_scope"),
        "monthly_rows": len(monthly),
        "comparative_eligible_months": sum(
            1 for row in monthly if isinstance(row, dict) and row.get("comparative_eligible") is True
        ),
        "quality_states": dict(sorted(quality_states.items())),
        "valid_pixel_fraction": valid_stats,
    }


def verify_lineage(report_path: Path, archive_path: Path, sidecar_path: Path | None = None) -> dict:
    """Check all archived report rows, package payload hashes and numerical audit.

    The function is read-only. Areas are compared at 1e-6 km² tolerance to
    account for JSON serialization while still detecting meaningful edits.
    """
    report_path = Path(report_path)
    archive_path = Path(archive_path)
    sidecar_path = Path(sidecar_path) if sidecar_path else Path(str(archive_path) + ".sha256")
    failures: list[dict] = []
    result = {
        "status": "FAIL",
        "report": str(report_path),
        "archive": str(archive_path),
        "archive_sha256": None,
        "expected_sha256": None,
        "checked_months": 0,
        "matched_areas": 0,
        "matched_quality_states": 0,
        "complete_tile_months": 0,
        "verified_payload_files": 0,
        "scientific_validation": None,
        "coverage_summary": [],
        "failures": failures,
    }

    try:
        digest = _sha256_file(archive_path)
        result["archive_sha256"] = digest
        expected_digest = sidecar_path.read_text(encoding="ascii").split()[0].lower()
        result["expected_sha256"] = expected_digest
        if len(expected_digest) != 64 or digest != expected_digest:
            _fail(failures, "ARCHIVE_SHA256_MISMATCH")
    except (OSError, IndexError, UnicodeDecodeError):
        _fail(failures, "ARCHIVE_OR_SIDECAR_UNREADABLE")
        return result

    try:
        report_payload = json.loads(report_path.read_text(encoding="utf-8"))
        reports = _report_objects(report_payload)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
        _fail(failures, "REPORT_INVALID")
        return result

    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos if not info.is_dir()]
            if len(names) != len(set(names)):
                _fail(failures, "DUPLICATE_ZIP_MEMBER")
            try:
                addon = _json_member(archive, ADDON_MANIFEST)
                audit = _json_member(archive, NUMERICAL_AUDIT)
            except ValueError as exc:
                _fail(failures, "ARCHIVE_MANIFEST_INVALID", str(exc))
                return result

            result["scientific_validation"] = addon.get("scientific_validation")
            if addon.get("scientific_validation") != "COMPUTED_UNVALIDATED":
                _fail(failures, "SCIENTIFIC_STATUS_UNEXPECTED")

            payload_files = addon.get("files")
            if not isinstance(payload_files, dict):
                _fail(failures, "ADDON_FILE_MANIFEST_INVALID")
                payload_files = {}
            expected_members = {ADDON_MANIFEST}
            name_set = set(names)
            for relative, metadata in payload_files.items():
                relative_path = PurePosixPath(str(relative))
                if (relative_path.is_absolute() or ".." in relative_path.parts
                        or "\\" in str(relative) or not relative_path.parts):
                    _fail(failures, "ADDON_PATH_INVALID", str(relative))
                    continue
                member = PREFIX + relative_path.as_posix()
                expected_members.add(member)
                if member not in name_set:
                    _fail(failures, "PAYLOAD_MEMBER_MISSING", str(relative))
                    continue
                try:
                    expected_bytes = int(metadata["bytes"])
                    expected_sha = str(metadata["sha256"]).lower()
                except (KeyError, TypeError, ValueError):
                    _fail(failures, "PAYLOAD_MANIFEST_ENTRY_INVALID", str(relative))
                    continue
                actual_size = 0
                hasher = hashlib.sha256()
                with archive.open(member, "r") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        actual_size += len(block)
                        hasher.update(block)
                result["verified_payload_files"] += 1
                if actual_size != expected_bytes:
                    _fail(failures, "PAYLOAD_SIZE_MISMATCH", str(relative))
                if hasher.hexdigest() != expected_sha:
                    _fail(failures, "PAYLOAD_SHA256_MISMATCH", str(relative))
            if name_set != expected_members:
                _fail(failures, "PAYLOAD_FILESET_MISMATCH")

            expected_months = addon.get("expected_months")
            if (audit.get("verification_state") != "PASS"
                    or audit.get("temporal_state") != "COMPLETE"
                    or audit.get("missing_months") != []
                    or audit.get("expected_months") != expected_months
                    or audit.get("checked_months") != expected_months
                    or len(audit.get("checks", [])) != expected_months
                    or any(check.get("status") != "PASS" for check in audit.get("checks", []))):
                _fail(failures, "NUMERICAL_AUDIT_INCOMPLETE")

            report_row_count = 0
            for report in reports:
                for series in report.get("series", []):
                    result["coverage_summary"].append(summarize_series_coverage(series))
                    job_id = series.get("job_id")
                    method_version = series.get("method_version")
                    if not isinstance(job_id, str) or not job_id:
                        _fail(failures, "REPORT_JOB_ID_MISSING")
                        continue
                    plan_path = f"{PREFIX}archive/{job_id}/plan.json"
                    try:
                        plan_bytes = archive.read(plan_path)
                        plan = json.loads(plan_bytes)
                        plan_file_sha256 = hashlib.sha256(plan_bytes).hexdigest()
                        planned_tiles = int(plan["grid"]["tile_count"])
                    except (ValueError, KeyError, TypeError):
                        _fail(failures, "JOB_PLAN_INVALID", job_id)
                        continue
                    if plan.get("grid", {}).get("method_version") != method_version:
                        _fail(failures, "JOB_METHOD_MISMATCH", job_id)

                    seen_months: set[str] = set()
                    for row in series.get("monthly", []):
                        report_row_count += 1
                        result["checked_months"] += 1
                        month = row.get("month")
                        if not isinstance(month, str) or month in seen_months:
                            _fail(failures, "REPORT_MONTH_INVALID_OR_DUPLICATE", f"{job_id}:{month}")
                            continue
                        seen_months.add(month)
                        result_path = f"{PREFIX}archive/{job_id}/months/{month}/result.json"
                        try:
                            monthly_result = _json_member(archive, result_path)
                            summary = monthly_result["summary"]
                        except (ValueError, KeyError, TypeError):
                            _fail(failures, "MONTH_RESULT_MISSING_OR_INVALID", f"{job_id}:{month}")
                            continue
                        if monthly_result.get("job_id") != job_id or monthly_result.get("month") != month:
                            _fail(failures, "MONTH_RESULT_IDENTITY_MISMATCH", f"{job_id}:{month}")
                        if monthly_result.get("plan_sha256") != plan_file_sha256:
                            _fail(failures, "MONTH_RESULT_PLAN_MISMATCH", f"{job_id}:{month}")
                        if summary.get("method_version") != method_version:
                            _fail(failures, "MONTH_RESULT_METHOD_MISMATCH", f"{job_id}:{month}")

                        matched = True
                        for archive_field, report_field in AREA_FIELDS:
                            actual = summary.get(archive_field)
                            published = row.get(report_field)
                            if actual is None or published is None:
                                same = actual is None and published is None
                            else:
                                try:
                                    actual_number = float(actual)
                                    published_number = float(published)
                                    same = (math.isfinite(actual_number) and math.isfinite(published_number)
                                            and abs(actual_number - published_number) <= 1e-6)
                                except (TypeError, ValueError):
                                    same = False
                            matched = matched and same
                        if matched:
                            result["matched_areas"] += 1
                        else:
                            _fail(failures, "REPORT_ARCHIVE_VALUE_MISMATCH", f"{job_id}:{month}")

                        if summary.get("state") == row.get("quality_state"):
                            result["matched_quality_states"] += 1
                        else:
                            _fail(failures, "REPORT_ARCHIVE_QUALITY_MISMATCH", f"{job_id}:{month}")
                        if (summary.get("completed_tiles") == planned_tiles
                                and summary.get("missing_tiles") == 0):
                            result["complete_tile_months"] += 1
                        else:
                            _fail(failures, "MONTH_TILE_SET_INCOMPLETE", f"{job_id}:{month}")
                        if (row.get("comparative_eligible")
                                and (not row.get("full_calendar_month")
                                     or row.get("quality_state") != "COMPLETE")):
                            _fail(failures, "INVALID_COMPARATIVE_ELIGIBILITY", f"{job_id}:{month}")

            if report_row_count != expected_months:
                _fail(failures, "REPORT_MONTH_COUNT_MISMATCH")
    except (OSError, zipfile.BadZipFile, RuntimeError):
        _fail(failures, "ARCHIVE_UNREADABLE")

    result["status"] = "PASS" if not failures else "FAIL"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True, help="Saved surface-area report JSON")
    parser.add_argument("--archive", type=Path, required=True, help="Open-water add-on ZIP")
    parser.add_argument("--sha256", type=Path, help="Checksum sidecar; defaults to ARCHIVE.zip.sha256")
    args = parser.parse_args()
    result = verify_lineage(args.report, args.archive, args.sha256)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
