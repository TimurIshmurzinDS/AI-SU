"""Deterministic seasonal trend diagnostics for monthly water-area series.

This module does not fill gaps and does not perform causal attribution.  The
reported confidence interval describes an OLS slope after subtracting each
calendar month's median; it is not the lower/upper water-classification bound.
Those classification bounds are fitted separately as a sensitivity check.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

import numpy as np
from scipy.stats import kendalltau, t

METHOD = "CALENDAR_MONTH_FIXED_EFFECT_OLS_V1"
MINIMUM_OBSERVED_MONTHS = 24
MINIMUM_COVERAGE_FRACTION = 0.65


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _month_index(value: str) -> int:
    parsed = date.fromisoformat(value + "-01")
    return parsed.year * 12 + parsed.month - 1


def _fit(rows: list[dict], field: str) -> dict | None:
    values = []
    grouped = defaultdict(list)
    for row in rows:
        value = _number(row.get(field))
        if value is None:
            continue
        month = int(str(row["month"])[5:7])
        grouped[month].append(value)
        values.append((row, value, month))
    if len(values) < 24 or len(grouped) < 6:
        return None
    origin = min(_month_index(str(row["month"])) for row, _, _ in values)
    x = np.asarray([(_month_index(str(row["month"])) - origin) / 12 for row, _, _ in values], dtype="float64")
    y = np.asarray([value for _, value, _ in values], dtype="float64")
    # Intercept + time + eleven calendar-month fixed effects.  Unlike simple
    # seasonal demeaning, this does not bias the time slope when a month is
    # missing from one year.
    design = np.column_stack([
        np.ones(len(values)), x,
        *[np.asarray([1.0 if month == candidate else 0.0 for _, _, month in values])
          for candidate in range(2, 13)],
    ])
    beta, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    degrees = len(y) - int(rank)
    if rank < 3 or degrees <= 0:
        return None
    fitted = design @ beta
    residual = y - fitted
    residual_sum = float(residual @ residual)
    total_sum = float(((y - y.mean()) ** 2).sum())
    covariance = residual_sum / degrees * np.linalg.pinv(design.T @ design)
    slope, stderr = float(beta[1]), math.sqrt(max(0.0, float(covariance[1, 1])))
    margin = float(t.ppf(0.975, degrees) * stderr)
    p_value = 0.0 if stderr == 0 and slope else 1.0 if stderr == 0 else float(2 * t.sf(abs(slope / stderr), degrees))
    seasonal_component = design[:, [0, *range(2, design.shape[1])]] @ beta[[0, *range(2, len(beta))]]
    tau = kendalltau(x, y - seasonal_component, nan_policy="omit")
    return {
        "slope": slope,
        "ci_low": slope - margin if math.isfinite(margin) else None,
        "ci_high": slope + margin if math.isfinite(margin) else None,
        "r_squared": 1 - residual_sum / total_sum if total_sum else 1.0,
        "p_value": p_value,
        "kendall_tau": float(tau.statistic) if tau.statistic is not None else None,
        "kendall_p_value": float(tau.pvalue) if tau.pvalue is not None else None,
    }


def _classification_slope_bounds(rows: list[dict]) -> tuple[float, float] | None:
    """Bound the fixed-effect OLS slope over each month's area interval.

    The OLS slope is a linear function of the response values. Fitting the
    lower and upper area series separately is not a valid bound: early-month
    coefficients are negative, so their interval endpoints reverse when
    translated into a slope. This computes the extrema using the signs of the
    slope's OLS weights. These are classification-sensitivity bounds, not a
    confidence interval.
    """
    values = []
    for row in rows:
        point = _number(row.get("area_km2"))
        if point is None:
            continue
        lower = _number(row.get("area_lower_km2"))
        upper = _number(row.get("area_upper_km2"))
        if lower is None or upper is None or lower > point or point > upper:
            return None
        values.append((row, lower, upper))
    if len(values) < 2:
        return None
    origin = min(_month_index(str(row["month"])) for row, _, _ in values)
    x = np.asarray([(_month_index(str(row["month"])) - origin) / 12
                    for row, _, _ in values], dtype="float64")
    months = [int(str(row["month"])[5:7]) for row, _, _ in values]
    design = np.column_stack([
        np.ones(len(values)), x,
        *[np.asarray([1.0 if month == candidate else 0.0 for month in months])
          for candidate in range(2, 13)],
    ])
    # The second row maps any response vector to its fitted annual trend.
    weights = np.linalg.pinv(design)[1, :]
    lower_slope = sum(
        float(weight) * (lower if weight >= 0 else upper)
        for weight, (_, lower, upper) in zip(weights, values)
    )
    upper_slope = sum(
        float(weight) * (upper if weight >= 0 else lower)
        for weight, (_, lower, upper) in zip(weights, values)
    )
    return float(lower_slope), float(upper_slope)


def _rounded(value, digits=6):
    return round(float(value), digits) if value is not None and math.isfinite(float(value)) else None


def seasonal_trend_diagnostics(monthly: list[dict]) -> dict:
    """Return an evidence-gated trend diagnostic for one comparable series."""
    expected = len(monthly)
    month_ids = [str(row.get("month") or "") for row in monthly]
    if len(set(month_ids)) != len(month_ids):
        raise ValueError("TREND_MONTHS_MUST_BE_UNIQUE")
    for month in month_ids:
        _month_index(month)
    observed = [row for row in monthly if _number(row.get("area_km2")) is not None]
    base = {
        "status": "INSUFFICIENT_DATA",
        "method": METHOD,
        "observed_months": len(observed),
        "expected_months": expected,
        "coverage_fraction": round(len(observed) / expected, 6) if expected else 0.0,
        "required_observed_months": MINIMUM_OBSERVED_MONTHS,
        "minimum_coverage_fraction": MINIMUM_COVERAGE_FRACTION,
        "interpolated_months": 0,
        "slope_km2_per_year": None,
        "slope_ci95_low": None,
        "slope_ci95_high": None,
        "r_squared": None,
        "p_value": None,
        "kendall_tau": None,
        "kendall_p_value": None,
        "lower_bound_slope_km2_per_year": None,
        "upper_bound_slope_km2_per_year": None,
        "interpretation": "INSUFFICIENT_DATA",
        "causal_attribution": False,
        "limitations": [
            "NO_GAP_FILLING",
            "CALENDAR_MONTH_FIXED_EFFECTS_ESTIMATED_FROM_AVAILABLE_YEARS",
            "OLS_CI_DOES_NOT_ACCOUNT_FOR_TEMPORAL_AUTOCORRELATION",
            "AREA_BOUNDS_ARE_CLASSIFICATION_SENSITIVITY_NOT_CONFIDENCE_INTERVALS",
        ],
    }
    if (expected == 0 or len(observed) < MINIMUM_OBSERVED_MONTHS
            or len(observed) / expected < MINIMUM_COVERAGE_FRACTION):
        return base
    central = _fit(observed, "area_km2")
    slope_bounds = _classification_slope_bounds(observed)
    if central is None:
        return base

    central_positive = central["ci_low"] is not None and central["ci_low"] > 0
    central_negative = central["ci_high"] is not None and central["ci_high"] < 0
    bounds_positive = bool(slope_bounds and slope_bounds[0] > 0)
    bounds_negative = bool(slope_bounds and slope_bounds[1] < 0)
    if central_positive and bounds_positive:
        interpretation = "INCREASING_ROBUST_TO_AREA_BOUNDS"
    elif central_negative and bounds_negative:
        interpretation = "DECREASING_ROBUST_TO_AREA_BOUNDS"
    elif central_positive or central_negative:
        interpretation = "DIRECTION_UNCERTAIN_ACROSS_AREA_BOUNDS"
    else:
        interpretation = "NO_SIGNIFICANT_MONOTONIC_CHANGE"

    return {
        **base,
        "status": "AVAILABLE",
        "slope_km2_per_year": _rounded(central["slope"]),
        "slope_ci95_low": _rounded(central["ci_low"]),
        "slope_ci95_high": _rounded(central["ci_high"]),
        "r_squared": _rounded(central["r_squared"]),
        "p_value": _rounded(central["p_value"], 8),
        "kendall_tau": _rounded(central["kendall_tau"]),
        "kendall_p_value": _rounded(central["kendall_p_value"], 8),
        "lower_bound_slope_km2_per_year": _rounded(slope_bounds[0] if slope_bounds else None),
        "upper_bound_slope_km2_per_year": _rounded(slope_bounds[1] if slope_bounds else None),
        "interpretation": interpretation,
    }
