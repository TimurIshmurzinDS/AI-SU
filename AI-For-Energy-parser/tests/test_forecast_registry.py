from __future__ import annotations

import json

import pytest

from src.forecast.models import ForecastModel, ForecastVariable
from src.forecast.registry import expected_lead_hours, load_model_registry


def test_registry_defines_official_models_and_unique_variables() -> None:
    registry = load_model_registry()

    assert set(registry) == {"gfs", "ifs", "aifs", "icon"}
    assert all(isinstance(model, ForecastModel) for model in registry.values())
    assert registry["gfs"].provider == "NOAA"
    assert registry["ifs"].provider == "ECMWF"
    assert registry["aifs"].provider == "ECMWF"
    assert registry["icon"].provider == "DWD"

    variables = [variable for model in registry.values() for variable in model.variables]
    assert all(isinstance(variable, ForecastVariable) for variable in variables)
    assert len({variable.variable_id for variable in variables}) >= 12
    for model in registry.values():
        ids = [variable.variable_id for variable in model.variables]
        assert len(ids) == len(set(ids))


@pytest.mark.parametrize("cycle_hour", [0, 6, 12, 18])
def test_gfs_cycles_reach_384_hours_with_mixed_steps(cycle_hour: int) -> None:
    leads = expected_lead_hours("gfs", cycle_hour)

    assert leads[0] == 0
    assert leads[-1] == 384
    assert 120 in leads and 121 not in leads and 123 in leads
    assert all(b - a == 1 for a, b in zip(leads[:120], leads[1:121]))


def test_ifs_long_and_short_cycles_have_distinct_limits() -> None:
    assert expected_lead_hours("ifs", 0)[-1] == 360
    assert expected_lead_hours("ifs", 12)[-1] == 360
    assert expected_lead_hours("ifs", 6)[-1] == 144
    assert expected_lead_hours("ifs", 18)[-1] == 144
    assert 144 in expected_lead_hours("ifs", 0)
    assert 147 not in expected_lead_hours("ifs", 0)
    assert 150 in expected_lead_hours("ifs", 0)


@pytest.mark.parametrize("cycle_hour", [0, 6, 12, 18])
def test_aifs_cycles_reach_360_hours(cycle_hour: int) -> None:
    leads = expected_lead_hours("aifs", cycle_hour)

    assert leads == tuple(range(0, 361, 6))


def test_icon_limit_depends_on_cycle() -> None:
    assert expected_lead_hours("icon", 0)[-1] == 180
    assert expected_lead_hours("icon", 12)[-1] == 180
    assert expected_lead_hours("icon", 6)[-1] == 120
    assert expected_lead_hours("icon", 18)[-1] == 120


def test_registry_models_and_values_are_immutable() -> None:
    model = load_model_registry()["gfs"]

    with pytest.raises((AttributeError, TypeError)):
        model.label = "changed"  # type: ignore[misc]
    with pytest.raises((AttributeError, TypeError)):
        model.variables += (model.variables[0],)  # type: ignore[misc]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("units", "furlongs/fortnight", "unknown units"),
        ("levels", ["secret_model_level"], "unknown level"),
    ],
)
def test_registry_rejects_unknown_units_and_levels(
    tmp_path, field: str, value, message: str
) -> None:
    payload = {
        "schema_version": 1,
        "variables": [
            {
                "variable_id": "air_temperature_2m",
                "label": "2 m air temperature",
                "kind": "scalar",
                "units": "K",
                "levels": ["2_m_above_ground"],
            }
        ],
        "models": [
            {
                "model_id": "test",
                "label": "Test",
                "provider": "TEST",
                "source_url": "https://example.test/model",
                "cycles_utc": [0],
                "spatial_resolution_degrees": 1.0,
                "lead_rules": {"0": [{"start": 0, "end": 1, "step": 1}]},
                "variables": ["air_temperature_2m"],
            }
        ],
    }
    payload["variables"][0][field] = value
    path = tmp_path / "forecast_models.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_model_registry(path)


def test_unknown_model_or_cycle_is_rejected() -> None:
    with pytest.raises(KeyError, match="unknown forecast model"):
        expected_lead_hours("not-a-model", 0)
    with pytest.raises(ValueError, match="cycle 3"):
        expected_lead_hours("gfs", 3)
