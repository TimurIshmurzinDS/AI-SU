from datetime import date
import math

import pytest


def _module():
    from scripts import audit_open_water_hac_sensitivity as module
    return module


def _monthly_rows(count=36):
    rows = []
    for offset in range(count):
        year, month0 = 2023 + (offset + 9) // 12, (offset + 9) % 12 + 1
        month = f"{year:04d}-{month0:02d}"
        # Exact linear signal plus a fixed, repeatable seasonal component.
        seasonal = 8 * math.sin(2 * math.pi * (month0 - 1) / 12)
        rows.append({"month": month, "area_km2": 100 + 2 * offset + seasonal,
                     "comparative_eligible": True})
    return rows


def test_hac_sensitivity_recovers_linear_slope_without_filling_months():
    series = {"object_scope": "TEST_RIVER", "monthly": _monthly_rows()}
    result = _module().analyse_series(series, lags=(1, 3, 6))

    assert result["status"] == "AVAILABLE"
    assert result["observed_months"] == 36
    assert result["slope_km2_per_year"] == pytest.approx(24, abs=1e-8)
    assert [row["lag_months"] for row in result["hac_sensitivity"]] == [1, 3, 6]
    assert all(row["ci95_low"] <= 24 <= row["ci95_high"] for row in result["hac_sensitivity"])
    assert result["interpolated_months"] == 0


def test_hac_sensitivity_preserves_existing_minimum_observation_gate():
    result = _module().analyse_series({"object_scope": "TEST_RIVER", "monthly": _monthly_rows(22)})

    assert result["status"] == "INSUFFICIENT_DATA"
    assert result["observed_months"] == 22
    assert result["hac_sensitivity"] == []


def test_hac_small_sample_correction_uses_observed_design_rank_not_column_count():
    rows = [row for row in _monthly_rows() if not row["month"].endswith("-01")]
    result = _module().analyse_series({"object_scope": "TEST_RIVER", "monthly": rows})

    assert result["observed_months"] == 33
    assert result["residual_degrees_of_freedom"] == 21
    assert result["slope_km2_per_year"] == pytest.approx(24, abs=1e-8)


def test_hac_sensitivity_rejects_duplicate_calendar_months():
    rows = _monthly_rows()
    rows[-1] = dict(rows[0])

    with pytest.raises(ValueError, match="HAC_MONTHS_MUST_BE_UNIQUE"):
        _module().analyse_series({"object_scope": "TEST_RIVER", "monthly": rows})

