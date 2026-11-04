"""Read-only exploratory HAC-lag sensitivity audit for saved water-area reports.

This does not change production trend estimates and does not establish scientific
validation. It reports how calendar-month fixed-effect OLS slope inference varies
under predeclared Newey-West lags, retaining real temporal gaps.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.stats import t

MINIMUM_OBSERVED_MONTHS = 24
MINIMUM_COVERAGE_FRACTION = 0.65
DEFAULT_LAGS = (1, 2, 3, 4, 6)


def _month_index(value: str) -> int:
    parsed = date.fromisoformat(value + "-01")
    if parsed.strftime("%Y-%m") != value:
        raise ValueError("HAC_MONTH_FORMAT_INVALID")
    return parsed.year * 12 + parsed.month - 1


def _finite_number(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def analyse_series(series: dict, *, lags: tuple[int, ...] = DEFAULT_LAGS) -> dict:
    """Calculate exploratory Newey-West CIs for one comparable monthly series."""
    if (not isinstance(series, dict) or not isinstance(series.get("monthly"), list)
            or not lags or any(type(lag) is not int or not 1 <= lag <= 12 for lag in lags)
            or len(set(lags)) != len(lags)):
        raise ValueError("HAC_SERIES_OR_LAGS_INVALID")
    all_months = [str(row.get("month") or "") for row in series["monthly"]]
    month_ids = [_month_index(month) for month in all_months]
    if len(set(month_ids)) != len(month_ids):
        raise ValueError("HAC_MONTHS_MUST_BE_UNIQUE")
    observed = []
    for row, index, month in zip(series["monthly"], month_ids, all_months):
        value = _finite_number(row.get("area_km2"))
        if row.get("comparative_eligible") is True and value is not None and value >= 0:
            observed.append((index, int(month[5:7]), value))
    observed.sort(key=lambda item: item[0])
    n = len(observed)
    expected = len(series["monthly"])
    result = {
        "object_scope": series.get("object_scope"),
        "series_id": series.get("series_id"),
        "status": "INSUFFICIENT_DATA",
        "method": "CALENDAR_MONTH_FIXED_EFFECTS_OLS_WITH_EXPLORATORY_NEWEY_WEST_LAG_SENSITIVITY_V1",
        "observed_months": n,
        "expected_months": expected,
        "coverage_fraction": round(n / expected, 6) if expected else 0.0,
        "interpolated_months": 0,
        "slope_km2_per_year": None,
        "ols_ci95_low": None,
        "ols_ci95_high": None,
        "hac_sensitivity": [],
        "limitations": [
            "EXPLORATORY_LAG_SENSITIVITY_NOT_A_PRESELECTED_PRODUCTION_INFERENCE_METHOD",
            "SMALL_SAMPLE_HAC_APPROXIMATION_REQUIRES_CAUTION",
            "NO_GAP_FILLING",
            "NOT_INDEPENDENT_CLASSIFICATION_VALIDATION",
        ],
    }
    if (expected == 0 or n < MINIMUM_OBSERVED_MONTHS
            or n / expected < MINIMUM_COVERAGE_FRACTION):
        return result
    if len({month for _, month, _ in observed}) < 6:
        return result

    indexes = np.asarray([row[0] for row in observed], dtype="int64")
    months = np.asarray([row[1] for row in observed], dtype="int64")
    values = np.asarray([row[2] for row in observed], dtype="float64")
    years = (indexes - indexes[0]) / 12.0
    design = np.column_stack([
        np.ones(n), years,
        *[(months == month).astype("float64") for month in range(2, 13)],
    ])
    beta, _, rank, _ = np.linalg.lstsq(design, values, rcond=None)
    degrees = n - int(rank)
    if rank < 3 or degrees <= 0:
        return result
    inverse = np.linalg.pinv(design.T @ design)
    residual = values - design @ beta
    ordinary_covariance = float(residual @ residual) / degrees * inverse
    slope = float(beta[1])
    ordinary_se = math.sqrt(max(0.0, float(ordinary_covariance[1, 1])))
    ordinary_margin = float(t.ppf(0.975, degrees) * ordinary_se)
    result.update({
        "status": "AVAILABLE",
        "slope_km2_per_year": round(slope, 6),
        "ols_ci95_low": round(slope - ordinary_margin, 6),
        "ols_ci95_high": round(slope + ordinary_margin, 6),
        "residual_degrees_of_freedom": degrees,
        "hac_small_sample_correction": "n/(n-rank)",
        "hac_ci_critical_value": "two-sided Student t with residual degrees of freedom",
    })
    score = design * residual[:, None]
    for lag in lags:
        meat = score.T @ score
        for offset in range(1, lag + 1):
            cross = np.zeros((design.shape[1], design.shape[1]), dtype="float64")
            weight = 1 - offset / (lag + 1)
            for position in range(offset, n):
                # Missing calendar months remain gaps, not adjacent samples.
                if indexes[position] - indexes[position - offset] == offset:
                    cross += np.outer(score[position], score[position - offset])
            meat += weight * (cross + cross.T)
        covariance = inverse @ meat @ inverse * (n / degrees)
        standard_error = math.sqrt(max(0.0, float(covariance[1, 1])))
        margin = float(t.ppf(0.975, degrees) * standard_error)
        p_value = (0.0 if standard_error == 0 and slope else 1.0 if standard_error == 0
                   else float(2 * t.sf(abs(slope / standard_error), degrees)))
        result["hac_sensitivity"].append({
            "lag_months": lag,
            "standard_error": round(standard_error, 6),
            "ci95_low": round(slope - margin, 6),
            "ci95_high": round(slope + margin, 6),
            "p_value": round(p_value, 8),
        })
    return result


def analyse_report(report: list[dict], *, lags: tuple[int, ...] = DEFAULT_LAGS) -> dict:
    if not isinstance(report, list) or not report or any(not isinstance(item, dict) for item in report):
        raise ValueError("HAC_REPORT_INVALID")
    analyses = []
    for item in report:
        if item.get("kind") != "surface_area_analysis" or not isinstance(item.get("series"), list):
            raise ValueError("HAC_REPORT_SCHEMA_INVALID")
        analyses.extend(analyse_series(series, lags=lags) for series in item["series"])
    return {
        "schema": "ai-su-water-trend-hac-sensitivity-audit/v1",
        "input_analysis_ids": [item.get("analysis_id") for item in report],
        "scientific_validation": "COMPUTED_UNVALIDATED",
        "interpretation": "EXPLORATORY_SENSITIVITY_ONLY_NOT_PRODUCTION_SIGNIFICANCE",
        "lag_months": list(lags),
        "series": analyses,
        "processing_jobs_started": 0,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Saved analytical-report.json; read-only input")
    args = parser.parse_args(argv)
    try:
        document = json.loads(args.report.read_text(encoding="utf-8"))
        result = analyse_report(document)
        print(json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        error = str(exc) if isinstance(exc, ValueError) and str(exc).startswith("HAC_") else type(exc).__name__
        print(json.dumps({"status": "ERROR", "error": error}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
