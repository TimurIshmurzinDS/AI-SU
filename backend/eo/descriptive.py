"""Deterministic descriptive diagnostics for comparable monthly area series.

The output contains observed statistics only. Missing months remain missing,
classification bounds remain distinct from confidence intervals, and no field
claims a causal explanation or a forecast.
"""
from __future__ import annotations

import math
from collections import defaultdict
from statistics import fmean, median, pstdev


METHOD = "OBSERVED_MONTHLY_DESCRIPTIVE_V1"


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _rounded(value, digits=6):
    return round(float(value), digits) if value is not None and math.isfinite(float(value)) else None


def _percentile(values: list[float], proportion: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * proportion
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _change(first: float, last: float) -> dict:
    return {
        "change_km2": _rounded(last - first),
        "change_percent": _rounded((last - first) / first * 100, 3) if first else None,
    }


def descriptive_diagnostics(monthly: list[dict], observations: list[dict] | None = None) -> dict:
    """Summarize distribution, coverage, uncertainty width and YoY changes."""
    observations = observations or []
    observed = [row for row in monthly if _number(row.get("area_km2")) is not None]
    values = [_number(row["area_km2"]) for row in observed]
    base = {
        "status": "NO_DATA" if not values else "AVAILABLE",
        "method": METHOD,
        "observed_months": len(values),
        "expected_months": len(monthly),
        "missing_months": len(monthly) - len(values),
        "interpolated_months": 0,
        "mean_km2": None,
        "median_km2": None,
        "standard_deviation_km2": None,
        "coefficient_of_variation_percent": None,
        "p10_km2": None,
        "p90_km2": None,
        "mean_valid_pixel_fraction": None,
        "minimum_valid_pixel_fraction": None,
        "mean_classification_band_width_km2": None,
        "maximum_classification_band_width_km2": None,
        "seasonal_median_range_km2": None,
        "largest_yoy_gain": None,
        "largest_yoy_loss": None,
        "causal_attribution": False,
        "limitations": [
            "OBSERVED_MONTHS_ONLY_NO_GAP_FILLING",
            "DESCRIPTIVE_STATISTICS_DO_NOT_ESTABLISH_TREND_OR_CAUSE",
            "CLASSIFICATION_BOUNDS_ARE_NOT_CONFIDENCE_INTERVALS",
        ],
    }
    if not values:
        return base

    mean = fmean(values)
    coverage = [value for row in observations
                if (value := _number(row.get("valid_pixel_fraction"))) is not None and 0 <= value <= 1]
    widths = []
    for row in observed:
        lower, upper = _number(row.get("area_lower_km2")), _number(row.get("area_upper_km2"))
        if lower is not None and upper is not None and upper >= lower:
            widths.append(upper - lower)

    by_month = {str(row["month"]): float(row["area_km2"]) for row in observed}
    yoy = []
    for month, value in sorted(by_month.items()):
        previous = f"{int(month[:4]) - 1}{month[4:]}"
        if previous in by_month:
            yoy.append({"from": previous, "to": month, **_change(by_month[previous], value)})
    gain = max(yoy, key=lambda row: row["change_km2"], default=None)
    loss = min(yoy, key=lambda row: row["change_km2"], default=None)
    if gain is not None and gain["change_km2"] <= 0:
        gain = None
    if loss is not None and loss["change_km2"] >= 0:
        loss = None

    calendar_values = defaultdict(list)
    for row in observed:
        calendar_values[str(row["month"])[5:7]].append(float(row["area_km2"]))
    seasonal_medians = [median(group) for group in calendar_values.values() if len(group) >= 2]

    return {
        **base,
        "mean_km2": _rounded(mean),
        "median_km2": _rounded(median(values)),
        "standard_deviation_km2": _rounded(pstdev(values)),
        "coefficient_of_variation_percent": _rounded(pstdev(values) / mean * 100, 3) if mean else None,
        "p10_km2": _rounded(_percentile(values, .1)),
        "p90_km2": _rounded(_percentile(values, .9)),
        "mean_valid_pixel_fraction": _rounded(fmean(coverage)) if coverage else None,
        "minimum_valid_pixel_fraction": _rounded(min(coverage)) if coverage else None,
        "mean_classification_band_width_km2": _rounded(fmean(widths)) if widths else None,
        "maximum_classification_band_width_km2": _rounded(max(widths)) if widths else None,
        "seasonal_median_range_km2": _rounded(max(seasonal_medians) - min(seasonal_medians)) if len(seasonal_medians) >= 2 else None,
        "largest_yoy_gain": gain,
        "largest_yoy_loss": loss,
    }

