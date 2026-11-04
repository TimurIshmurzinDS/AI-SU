"""Strict intake and read-only comparison for independent reference areas.

Reference observations are never silently mixed across object scopes or AOI
versions. A comparison is not promoted to scientific validation by this module;
formal acceptance remains an external governance step.
"""
from __future__ import annotations

import math
import re
import argparse
import json
from datetime import datetime
from pathlib import Path
from statistics import fmean
from urllib.parse import urlsplit


SCHEMA = "open-water-reference-observations/v1"
SCOPES = {"BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"}
SCOPE_ENTITIES = {
    "BALKHASH_LAKE": "ent_574a2e7e7c6d589ea0162d407a844559",
    "ILI_KAZAKHSTAN_RIVER": "ent_b4e4255bf6645527b05a0e2871dc4520",
    "ILI_DELTA": "ent_b4e4255bf6645527b05a0e2871dc4520",
}
MONTH = re.compile(r"20\d{2}-(?:0[1-9]|1[0-2])\Z")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,199}\Z")
ENTITY = re.compile(r"ent_[A-Za-z0-9_-]{1,180}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def _valid_https(value) -> bool:
    try:
        parsed = urlsplit(str(value))
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def _finite_nonnegative(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result >= 0 else None


def validate_reference_document(document: dict) -> list[dict]:
    """Validate a ministry/reference payload and return normalized observations."""
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise ValueError("REFERENCE_DOCUMENT_SCHEMA_INVALID")
    rows = document.get("observations")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10_000:
        raise ValueError("REFERENCE_DOCUMENT_OBSERVATIONS_INVALID")
    normalized, identifiers = [], set()
    for source_row in rows:
        row = dict(source_row) if isinstance(source_row, dict) else {}
        source = row.get("source") if isinstance(row.get("source"), dict) else {}
        value = _finite_nonnegative(row.get("value_km2"))
        retrieved = str(source.get("retrieved_at") or "")
        try:
            timestamp = datetime.fromisoformat(retrieved.replace("Z", "+00:00"))
        except ValueError:
            timestamp = None
        valid = (
            IDENTIFIER.fullmatch(str(row.get("observation_id") or ""))
            and ENTITY.fullmatch(str(row.get("canonical_entity_id") or ""))
            and row.get("object_scope") in SCOPES
            and MONTH.fullmatch(str(row.get("month") or ""))
            and row.get("metric") == "surface_water_area"
            and row.get("unit") == "km2"
            and value is not None
            and SHA256.fullmatch(str(row.get("analysis_geometry_sha256") or ""))
            and 3 <= len(str(row.get("method") or "")) <= 500
            and 2 <= len(str(source.get("organization") or "")) <= 300
            and _valid_https(source.get("document_url"))
            and timestamp is not None and timestamp.tzinfo is not None
        )
        identifier = str(row.get("observation_id") or "")
        if not valid or identifier in identifiers:
            raise ValueError("REFERENCE_OBSERVATION_INVALID")
        identifiers.add(identifier)
        normalized.append({**row, "value_km2": value, "source": dict(source)})
    return normalized


def compare_monthly_reference(monthly: list[dict], references: list[dict], *,
                              object_scope: str, geometry_sha256: str) -> dict:
    """Compare exact compatible months without interpolation or AOI substitution."""
    if object_scope not in SCOPES or not SHA256.fullmatch(geometry_sha256):
        raise ValueError("REFERENCE_COMPARISON_TARGET_INVALID")
    normalized = validate_reference_document({"schema": SCHEMA, "observations": references})
    computed = {str(row.get("month")): row for row in monthly
                if MONTH.fullmatch(str(row.get("month") or ""))
                and _finite_nonnegative(row.get("area_km2")) is not None}
    matches, excluded = [], []
    for reference in normalized:
        reason = None
        if reference["object_scope"] != object_scope:
            reason = "OBJECT_SCOPE_MISMATCH"
        elif reference["canonical_entity_id"] != SCOPE_ENTITIES[object_scope]:
            reason = "CANONICAL_ENTITY_MISMATCH"
        elif reference["analysis_geometry_sha256"] != geometry_sha256:
            reason = "ANALYSIS_GEOMETRY_MISMATCH"
        elif reference["month"] not in computed:
            reason = "COMPUTED_MONTH_UNAVAILABLE"
        if reason:
            excluded.append({"observation_id": reference["observation_id"], "reason": reason})
            continue
        row = computed[reference["month"]]
        estimate, official = float(row["area_km2"]), float(reference["value_km2"])
        lower, upper = _finite_nonnegative(row.get("area_lower_km2")), _finite_nonnegative(row.get("area_upper_km2"))
        difference = estimate - official
        matches.append({
            "month": reference["month"], "observation_id": reference["observation_id"],
            "computed_km2": estimate, "reference_km2": official,
            "difference_km2": round(difference, 6),
            "absolute_error_km2": round(abs(difference), 6),
            "within_classification_bounds": bool(lower is not None and upper is not None and lower <= official <= upper),
            "source": reference["source"], "reference_method": reference["method"],
        })
    errors = [row["difference_km2"] for row in matches]
    summary = {
        "mean_absolute_error_km2": round(fmean(abs(value) for value in errors), 6) if errors else None,
        "mean_bias_km2": round(fmean(errors), 6) if errors else None,
        "root_mean_squared_error_km2": round(math.sqrt(fmean(value * value for value in errors)), 6) if errors else None,
        "within_classification_bounds_fraction": round(
            sum(row["within_classification_bounds"] for row in matches) / len(matches), 6
        ) if matches else None,
    }
    return {
        "schema": "open-water-reference-comparison/v1",
        "status": "AVAILABLE" if matches else "NO_COMPARABLE_REFERENCE",
        "object_scope": object_scope,
        "analysis_geometry_sha256": geometry_sha256,
        "matched_months": len(matches),
        "matches": matches,
        "excluded": excluded,
        "summary": summary,
        "interpolated_months": 0,
        "scientific_validation": "REFERENCE_COMPARISON_ONLY_NOT_INDEPENDENT_VALIDATION",
        "limitations": [
            "EXACT_AOI_CHECKSUM_REQUIRED",
            "REFERENCE_METHOD_MAY_DIFFER_FROM_SENTINEL_CLASSIFICATION",
            "FORMAL_SCIENTIFIC_ACCEPTANCE_NOT_PERFORMED",
        ],
    }


def compare_job_reference(job_path, document: dict) -> dict:
    """Load verified completed months from a job and compare a reference document."""
    from . import archive_jobs

    path = Path(job_path)
    plan = archive_jobs._load(path / "plan.json")
    monthly = []
    for month in plan["months"]:
        try:
            row = archive_jobs.load_month_result(path, month)
        except (OSError, ValueError, KeyError):
            continue
        monthly.append({
            "month": month,
            "area_km2": row.get("water_area_km2"),
            "area_lower_km2": row.get("water_area_lower_km2"),
            "area_upper_km2": row.get("water_area_upper_km2"),
        })
    result = compare_monthly_reference(
        monthly, validate_reference_document(document),
        object_scope=plan["provenance"]["scope"],
        geometry_sha256=plan["grid"]["geometry_sha256"],
    )
    return {**result, "job_id": path.name, "completed_months": len(monthly)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare verified open-water months with an exact official/reference series")
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    args = parser.parse_args()
    document = json.loads(args.reference.read_text(encoding="utf-8"))
    print(json.dumps(compare_job_reference(args.job, document), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

