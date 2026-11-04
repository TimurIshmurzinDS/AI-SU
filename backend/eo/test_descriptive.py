from backend.eo.descriptive import descriptive_diagnostics


def test_descriptive_diagnostics_reports_distribution_quality_and_yoy_extremes():
    monthly = [
        {"month": "2024-01", "area_km2": 10, "area_lower_km2": 9, "area_upper_km2": 12},
        {"month": "2024-02", "area_km2": 20, "area_lower_km2": 18, "area_upper_km2": 23},
        {"month": "2025-01", "area_km2": 13, "area_lower_km2": 12, "area_upper_km2": 15},
        {"month": "2025-02", "area_km2": 16, "area_lower_km2": 15, "area_upper_km2": 18},
        {"month": "2025-03", "area_km2": None},
    ]
    observations = [
        {"date": "2024-01-01", "valid_pixel_fraction": .9},
        {"date": "2024-02-01", "valid_pixel_fraction": .8},
        {"date": "2025-01-01", "valid_pixel_fraction": 1},
        {"date": "2025-02-01", "valid_pixel_fraction": .7},
    ]

    result = descriptive_diagnostics(monthly, observations)

    assert result["status"] == "AVAILABLE"
    assert result["observed_months"] == 4
    assert result["missing_months"] == 1
    assert result["mean_km2"] == 14.75
    assert result["median_km2"] == 14.5
    assert result["standard_deviation_km2"] == 3.699662
    assert result["mean_valid_pixel_fraction"] == .85
    assert result["minimum_valid_pixel_fraction"] == .7
    assert result["mean_classification_band_width_km2"] == 3.5
    assert result["maximum_classification_band_width_km2"] == 5
    assert result["largest_yoy_gain"] == {"from": "2024-01", "to": "2025-01", "change_km2": 3.0, "change_percent": 30.0}
    assert result["largest_yoy_loss"] == {"from": "2024-02", "to": "2025-02", "change_km2": -4.0, "change_percent": -20.0}
    assert result["interpolated_months"] == 0


def test_descriptive_diagnostics_never_fabricates_empty_series():
    result = descriptive_diagnostics([{"month": "2024-01", "area_km2": None}], [])
    assert result["status"] == "NO_DATA"
    assert result["mean_km2"] is None
    assert result["largest_yoy_gain"] is None

