import json
from pathlib import Path
import subprocess
import sys

from scripts.audit_open_water_trend_bounds import audit_report


ROOT = Path(__file__).resolve().parents[1]


def test_saved_ili_balkhash_report_recomputes_ordered_classification_slope_bounds():
    report = json.loads((ROOT / "release/open-water-final-20261023/analytical-report.json").read_text(encoding="utf-8"))

    audit = audit_report(report)

    assert audit["scientific_validation"] == "COMPUTED_UNVALIDATED"
    assert audit["processing_jobs_started"] == 0
    by_scope = {item["object_scope"]: item for item in audit["series"]}
    assert set(by_scope) == {"BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"}
    assert by_scope["BALKHASH_LAKE"]["recomputed"]["status"] == "INSUFFICIENT_DATA"
    assert by_scope["ILI_DELTA"]["previous_classification_slope_bounds_km2_per_year"] == [-3.712018, -10.280402]
    delta = by_scope["ILI_DELTA"]["recomputed"]
    assert delta["expected_months"] == 37
    assert delta["coverage_fraction"] == round(27 / 37, 6)
    assert delta["lower_bound_slope_km2_per_year"] == -10.46732
    assert delta["upper_bound_slope_km2_per_year"] == -3.5251
    river = by_scope["ILI_KAZAKHSTAN_RIVER"]["recomputed"]
    assert river["lower_bound_slope_km2_per_year"] == -13.790766
    assert river["upper_bound_slope_km2_per_year"] == -12.072624


def test_trend_bounds_audit_rejects_missing_required_water_series():
    try:
        audit_report([{"kind": "surface_area_analysis", "series": []}])
    except ValueError as exc:
        assert str(exc) == "TREND_BOUNDS_REQUIRED_SERIES_MISSING"
    else:
        raise AssertionError("audit must not silently accept an incomplete three-series report")


def test_trend_bounds_audit_cli_runs_from_repository_root():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts/audit_open_water_trend_bounds.py"),
         str(ROOT / "release/open-water-final-20261023/analytical-report.json")],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["schema"] == "ai-su-open-water-trend-bounds-audit/v1"
