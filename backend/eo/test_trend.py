import math

import pytest

from backend.eo.trend import seasonal_trend_diagnostics


def _series(slope_per_year: float, *, months: int = 36):
    rows = []
    for index in range(months):
        year, month = 2023 + index // 12, index % 12 + 1
        seasonal = 25 * math.sin((month - 1) / 12 * 2 * math.pi)
        value = 1000 + seasonal + slope_per_year * index / 12
        rows.append({
            "month": f"{year:04d}-{month:02d}",
            "area_km2": value,
            "area_lower_km2": value - 5,
            "area_upper_km2": value + 5,
        })
    return rows


def test_seasonally_adjusted_diagnostic_recovers_known_trend_without_interpolation():
    rows = _series(18)
    rows[5]["area_km2"] = None
    rows[5]["area_lower_km2"] = None
    rows[5]["area_upper_km2"] = None

    result = seasonal_trend_diagnostics(rows)

    assert result["status"] == "AVAILABLE"
    assert result["method"] == "CALENDAR_MONTH_FIXED_EFFECT_OLS_V1"
    assert result["observed_months"] == 35
    assert result["expected_months"] == 36
    assert result["interpolated_months"] == 0
    assert result["slope_km2_per_year"] == pytest.approx(18, abs=0.8)
    assert result["slope_ci95_low"] > 0
    assert result["interpretation"] == "INCREASING_ROBUST_TO_AREA_BOUNDS"
    assert result["causal_attribution"] is False


def test_diagnostic_refuses_short_or_sparse_series():
    result = seasonal_trend_diagnostics(_series(10, months=12))
    assert result["status"] == "INSUFFICIENT_DATA"
    assert result["required_observed_months"] == 24
    assert result["slope_km2_per_year"] is None


def test_area_bounds_can_make_trend_direction_explicitly_uncertain():
    rows = _series(12)
    for index, row in enumerate(rows):
        value = row["area_km2"]
        row["area_lower_km2"] = value - 5 - index * 1.5
        row["area_upper_km2"] = value + 5 + index * 1.5

    result = seasonal_trend_diagnostics(rows)

    assert result["status"] == "AVAILABLE"
    assert result["slope_km2_per_year"] > 0
    assert result["lower_bound_slope_km2_per_year"] < 0
    assert result["upper_bound_slope_km2_per_year"] > 0
    assert result["interpretation"] == "DIRECTION_UNCERTAIN_ACROSS_AREA_BOUNDS"


def test_area_bound_slopes_are_ordered_extrema_when_an_early_upper_bound_widens():
    rows = _series(12)
    first = rows[0]
    first["area_lower_km2"] = first["area_km2"]
    first["area_upper_km2"] = first["area_km2"] + 1000

    result = seasonal_trend_diagnostics(rows)

    assert result["status"] == "AVAILABLE"
    assert result["lower_bound_slope_km2_per_year"] < result["slope_km2_per_year"]
    assert result["slope_km2_per_year"] < result["upper_bound_slope_km2_per_year"]

