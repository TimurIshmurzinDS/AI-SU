import pytest

from scripts.audit_open_water_matched_seasons import analyze_matched_seasons


SCOPES = ("BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA")


def _report():
    report = [{"series": []}]
    bases = dict(zip(SCOPES, (100.0, 500.0, 200.0)))
    yearly = dict(zip(SCOPES, (-10.0, -20.0, 5.0)))
    months = (4, 5, 6)
    for scope in SCOPES:
        monthly = []
        for year in (2024, 2025, 2026):
            for month_index, month in enumerate(months):
                monthly.append({
                    "month": f"{year}-{month:02d}",
                    "area_km2": bases[scope] + month_index * 20 + (year - 2024) * yearly[scope],
                    "comparative_eligible": True,
                })
        monthly.append({"month": "2025-03", "area_km2": 999999.0,
                        "comparative_eligible": False})
        report[0]["series"].append({"object_scope": scope, "series_id": scope,
                                    "monthly": monthly})
    return report


def test_matched_season_uses_only_comparable_common_months_and_reports_descriptive_deltas():
    result = analyze_matched_seasons(_report())

    assert result["common_comparable_months"] == [
        "2024-04", "2024-05", "2024-06",
        "2025-04", "2025-05", "2025-06",
        "2026-04", "2026-05", "2026-06",
    ]
    assert result["matched_calendar_months"] == [4, 5, 6]
    assert result["trend_inference"] == "NOT_COMPUTED_DESCRIPTIVE_ONLY"
    assert result["sample_adequacy"] == "BELOW_24_MONTHS_OR_65_PERCENT_COVERAGE"
    balkhash = result["series"]["BALKHASH_LAKE"]
    assert balkhash["annual_matched_medians_km2"] == {
        "2024": 120.0, "2025": 110.0, "2026": 100.0,
    }
    assert balkhash["matched_2024_to_2026_change_km2"] == -20.0
    assert balkhash["matched_2024_to_2026_change_percent"] == -16.666667
    assert balkhash["paired_month_change_signs_2024_to_2026"] == {
        "positive": 0, "negative": 3, "zero": 0,
    }


def test_matched_season_rejects_duplicate_or_missing_required_series():
    report = _report()
    report[0]["series"].append(report[0]["series"][0])
    with pytest.raises(ValueError, match="MATCHED_SEASON_SCOPE_DUPLICATE"):
        analyze_matched_seasons(report)
