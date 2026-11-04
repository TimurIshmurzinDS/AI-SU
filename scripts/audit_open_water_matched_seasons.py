"""Read-only descriptive comparison on common months across three water-area series."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys


REQUIRED_SCOPES = ("BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA")


def _month_index(value: str) -> tuple[int, int]:
    try:
        parsed = date.fromisoformat(value + "-01")
    except (TypeError, ValueError) as exc:
        raise ValueError("MATCHED_SEASON_MONTH_INVALID") from exc
    if parsed.strftime("%Y-%m") != value:
        raise ValueError("MATCHED_SEASON_MONTH_INVALID")
    return parsed.year, parsed.month


def _report_series(report: list[dict]) -> dict[str, dict]:
    if not isinstance(report, list) or not report:
        raise ValueError("MATCHED_SEASON_REPORT_INVALID")
    found = {}
    for item in report:
        if not isinstance(item, dict) or not isinstance(item.get("series"), list):
            raise ValueError("MATCHED_SEASON_REPORT_INVALID")
        for series in item["series"]:
            scope = series.get("object_scope") if isinstance(series, dict) else None
            if scope not in REQUIRED_SCOPES:
                continue
            if scope in found:
                raise ValueError("MATCHED_SEASON_SCOPE_DUPLICATE")
            found[scope] = series
    if set(found) != set(REQUIRED_SCOPES):
        raise ValueError("MATCHED_SEASON_REQUIRED_SCOPES_MISSING")
    return found


def analyze_matched_seasons(report: list[dict]) -> dict:
    """Compute matched-year medians on exact common eligible dates, without inference."""
    series = _report_series(report)
    values_by_scope = {}
    expected = {}
    for scope, row in series.items():
        monthly = row.get("monthly")
        if not isinstance(monthly, list):
            raise ValueError("MATCHED_SEASON_MONTHLY_INVALID")
        expected[scope] = len(monthly)
        values, seen = {}, set()
        for month_row in monthly:
            if not isinstance(month_row, dict):
                raise ValueError("MATCHED_SEASON_MONTHLY_INVALID")
            month = month_row.get("month")
            _month_index(month)
            if month in seen:
                raise ValueError("MATCHED_SEASON_MONTH_DUPLICATE")
            seen.add(month)
            if month_row.get("comparative_eligible") is not True:
                continue
            value = month_row.get("area_km2")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                continue
            values[month] = float(value)
        values_by_scope[scope] = values

    common = sorted(set.intersection(*(set(values_by_scope[scope]) for scope in REQUIRED_SCOPES)))
    if not common:
        raise ValueError("MATCHED_SEASON_NO_COMMON_MONTHS")
    years = sorted({_month_index(month)[0] for month in common})
    common_calendar_months = [month for month in range(1, 13)
                              if all(f"{year:04d}-{month:02d}" in common for year in years)]
    results = {}
    for scope in REQUIRED_SCOPES:
        annual = {}
        for year in years:
            cohort = [values_by_scope[scope][f"{year:04d}-{month:02d}"]
                      for month in common_calendar_months
                      if f"{year:04d}-{month:02d}" in values_by_scope[scope]]
            if cohort:
                annual[str(year)] = round(statistics.median(cohort), 6)
        first_year, last_year = str(years[0]), str(years[-1])
        if first_year in annual and last_year in annual and common_calendar_months:
            paired_deltas = [
                values_by_scope[scope][f"{years[-1]:04d}-{month:02d}"]
                - values_by_scope[scope][f"{years[0]:04d}-{month:02d}"]
                for month in common_calendar_months
            ]
            start_median, end_median = annual[first_year], annual[last_year]
            change = round(end_median - start_median, 6)
            change_percent = round((end_median / start_median - 1) * 100, 6) if start_median else None
            signs = {"positive": sum(delta > 0 for delta in paired_deltas),
                     "negative": sum(delta < 0 for delta in paired_deltas),
                     "zero": sum(delta == 0 for delta in paired_deltas)}
            median_paired_change = round(statistics.median(paired_deltas), 6)
        else:
            change = change_percent = median_paired_change = None
            signs = {"positive": 0, "negative": 0, "zero": 0}
        results[scope] = {
            "series_id": series[scope].get("series_id"),
            "annual_matched_medians_km2": annual,
            "matched_2024_to_2026_change_km2": change,
            "matched_2024_to_2026_change_percent": change_percent,
            "median_paired_month_change_km2": median_paired_change,
            "paired_month_change_signs_2024_to_2026": signs,
        }

    max_expected = max(expected.values())
    n = len(common)
    common_fraction = n / max_expected if max_expected else None
    sample_adequacy = ("MEETS_MINIMUM_SAMPLE_NOT_INFERRED"
                       if n >= 24 and common_fraction is not None and common_fraction >= .65
                       and len(common_calendar_months) >= 6
                       else "BELOW_24_MONTHS_OR_65_PERCENT_COVERAGE")
    return {
        "schema": "ai-su-open-water-matched-season-audit/v1",
        "status": "PASS",
        "method": "DESCRIPTIVE_MEDIANS_ON_IDENTICAL_COMPARATIVE_MONTHS",
        "required_scopes": list(REQUIRED_SCOPES),
        "common_comparable_months": common,
        "common_comparable_month_count": n,
        "common_comparable_fraction_of_longest_series": round(common_fraction, 6) if common_fraction is not None else None,
        "years": years,
        "matched_calendar_months": common_calendar_months,
        "matched_observations_per_series": len(common_calendar_months) * len(years),
        "sample_adequacy": sample_adequacy,
        "trend_inference": "NOT_COMPUTED_DESCRIPTIVE_ONLY",
        "series": results,
        "scientific_validation": "COMPUTED_UNVALIDATED",
        "limitations": [
            "Only rows explicitly marked comparative_eligible with finite nonnegative area are used.",
            "Matched annual medians describe common calendar months; they are not full-year estimates.",
            "No trend test, confidence interval, causal attribution, interpolation, or accuracy claim is produced.",
            "Surface-water estimates remain dependent on AOI definitions and source classification quality.",
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        payload = args.report.read_bytes()
        result = analyze_matched_seasons(json.loads(payload.decode("utf-8")))
        result["source_report"] = str(args.report)
        result["source_report_sha256"] = hashlib.sha256(payload).hexdigest()
        serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(serialized, encoding="utf-8")
        print(serialized, end="")
        return 0
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        error = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("MATCHED_") else type(exc).__name__
        print(json.dumps({"status": "ERROR", "error": error}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
