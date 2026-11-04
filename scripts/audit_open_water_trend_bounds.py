"""Recompute fixed-effect trend diagnostics and exact area-interval slope bounds.

The input is a saved analytical report. This audit is read-only and starts no
satellite jobs; it keeps the original diagnostic beside the recomputation so a
corrected result cannot be mistaken for the immutable source snapshot.
"""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.eo.trend import seasonal_trend_diagnostics

REQUIRED_SCOPES = {"BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"}


def audit_report(report: list[dict]) -> dict:
    if not isinstance(report, list) or not report:
        raise ValueError("TREND_BOUNDS_REPORT_INVALID")
    found: dict[str, tuple[dict, dict]] = {}
    analysis_ids = []
    for entity in report:
        if not isinstance(entity, dict) or entity.get("kind") != "surface_area_analysis":
            raise ValueError("TREND_BOUNDS_REPORT_SCHEMA_INVALID")
        if not isinstance(entity.get("series"), list):
            raise ValueError("TREND_BOUNDS_REPORT_SCHEMA_INVALID")
        analysis_ids.append(entity.get("analysis_id"))
        for series in entity["series"]:
            if not isinstance(series, dict):
                raise ValueError("TREND_BOUNDS_SERIES_INVALID")
            scope = series.get("object_scope")
            if scope not in REQUIRED_SCOPES:
                continue
            if scope in found:
                raise ValueError("TREND_BOUNDS_SCOPE_DUPLICATE")
            found[scope] = (entity, series)
    if set(found) != REQUIRED_SCOPES:
        raise ValueError("TREND_BOUNDS_REQUIRED_SERIES_MISSING")

    audited = []
    for scope in sorted(REQUIRED_SCOPES):
        entity, series = found[scope]
        monthly = series.get("monthly")
        if not isinstance(monthly, list):
            raise ValueError("TREND_BOUNDS_MONTHLY_INVALID")
        comparable_monthly = []
        eligible_count = 0
        seen = set()
        for row in monthly:
            if not isinstance(row, dict):
                raise ValueError("TREND_BOUNDS_MONTH_INVALID")
            month = row.get("month")
            try:
                parsed = date.fromisoformat(str(month) + "-01")
            except (TypeError, ValueError) as exc:
                raise ValueError("TREND_BOUNDS_MONTH_INVALID") from exc
            if parsed.strftime("%Y-%m") != month or month in seen:
                raise ValueError("TREND_BOUNDS_MONTH_INVALID")
            seen.add(month)
            if row.get("comparative_eligible") is True and row.get("quality_state") == "COMPLETE":
                eligible_count += 1
                comparable_monthly.append(row)
            else:
                comparable_monthly.append({
                    **row, "area_km2": None, "area_lower_km2": None, "area_upper_km2": None,
                })

        previous = series.get("trend_diagnostics") or {}
        recomputed = seasonal_trend_diagnostics(comparable_monthly)
        low = recomputed.get("lower_bound_slope_km2_per_year")
        high = recomputed.get("upper_bound_slope_km2_per_year")
        if low is not None and high is not None and low > high:
            raise ValueError("TREND_BOUNDS_INTERNAL_ORDER_ERROR")
        audited.append({
            "entity_id": entity.get("entity_id"),
            "analysis_id": entity.get("analysis_id"),
            "object_scope": scope,
            "series_id": series.get("series_id"),
            "aoi_spatial_id": series.get("aoi_spatial_id"),
            "aoi_checksum": series.get("aoi_checksum"),
            "method_version": series.get("method_version"),
            "monthly_rows": len(monthly),
            "eligible_complete_months": eligible_count,
            "previous_classification_slope_bounds_km2_per_year": [
                previous.get("lower_bound_slope_km2_per_year"),
                previous.get("upper_bound_slope_km2_per_year"),
            ],
            "recomputed": recomputed,
        })

    return {
        "schema": "ai-su-open-water-trend-bounds-audit/v1",
        "input_analysis_ids": analysis_ids,
        "required_scopes": sorted(REQUIRED_SCOPES),
        "method": "CALENDAR_MONTH_FIXED_EFFECT_OLS_WITH_EXACT_CLASSIFICATION_INTERVAL_SLOPE_EXTREMA_V2",
        "scientific_validation": "COMPUTED_UNVALIDATED",
        "interpretation": "DESCRIPTIVE_DIAGNOSTIC_NOT_CAUSAL; OLS INTERVAL DOES NOT ACCOUNT FOR TEMPORAL AUTOCORRELATION",
        "processing_jobs_started": 0,
        "series": audited,
        "limitations": [
            "Only complete rows already marked comparative_eligible are used.",
            "Classification slope bounds are exact extrema over the supplied month-wise area intervals, not statistical confidence intervals.",
            "No independent dated reference labels were available; no accuracy claim is made.",
            "No satellite data is downloaded and no archive/job is modified.",
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Saved analytical-report.json; read-only input")
    parser.add_argument("--output", type=Path, help="Create a new JSON audit file; existing files are never overwritten")
    args = parser.parse_args(argv)
    try:
        source_bytes = args.report.read_bytes()
        report = json.loads(source_bytes.decode("utf-8"))
        result = audit_report(report)
        result["source_report"] = args.report.name
        result["source_report_sha256"] = hashlib.sha256(source_bytes).hexdigest()
        serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(serialized)
        print(serialized, end="")
        return 0
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        error = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("TREND_BOUNDS_") else type(exc).__name__
        print(json.dumps({"status": "ERROR", "error": error}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
