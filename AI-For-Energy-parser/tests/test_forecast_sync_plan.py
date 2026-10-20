from pathlib import Path

import pytest

from src.orchestration.forecast_sync import (
    build_forecast_sync_plan,
    run_forecast_sync_plan,
)


def test_default_plan_contains_all_registered_operational_models_with_bounded_horizons():
    stages = build_forecast_sync_plan()

    assert [(stage.model_id, stage.max_lead_hour) for stage in stages] == [
        ("gfs", 168), ("ifs", 240), ("aifs", 240), ("icon", 120),
    ]
    assert "precipitation_rate" in stages[0].variables
    assert "precipitation_rate" in stages[1].variables
    assert "precipitation_rate" not in stages[2].variables
    assert "precipitation_rate" in stages[3].variables
    assert all(0 < len(stage.variables) <= 9 for stage in stages)
    assert all("--apply" not in stage.command for stage in stages)
    assert all("--max-lead-hour" in stage.command for stage in stages)


def test_apply_and_model_specific_extended_horizons_are_explicit():
    stages = build_forecast_sync_plan(profile="extended", apply=True)

    assert [(stage.model_id, stage.max_lead_hour) for stage in stages] == [
        ("gfs", 384),
        ("ifs", 360),
        ("aifs", 360),
        ("icon", 180),
    ]
    assert all(stage.command[-1] == "--apply" for stage in stages)


def test_models_are_exact_and_unknown_models_are_rejected():
    with pytest.raises(ValueError, match="unsupported scheduled model"):
        build_forecast_sync_plan(models=("gfs", "made-up-model"))


def test_one_provider_failure_does_not_skip_the_other(tmp_path):
    seen = []

    def execute(stage):
        seen.append(stage.model_id)
        stage.status = "FAILED" if stage.model_id == "gfs" else "SUCCESS"
        stage.return_code = 1 if stage.model_id == "gfs" else 0
        stage.error = "provider unavailable" if stage.model_id == "gfs" else None
        return stage

    result = run_forecast_sync_plan(
        apply=False,
        executor=execute,
        report_path=tmp_path / "forecast-sync.json",
    )

    assert seen == ["gfs", "ifs", "aifs", "icon"]
    assert result.failed == 1
    assert result.success == 3
    assert result.apply is False
    assert Path(result.report_path).is_file()


def test_profile_and_model_environment_are_not_credentials():
    rendered = " ".join(" ".join(stage.command) for stage in build_forecast_sync_plan())
    assert "TOKEN" not in rendered.upper()
    assert "PASSWORD" not in rendered.upper()
    assert "SECRET" not in rendered.upper()
