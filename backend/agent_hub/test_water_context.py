import pytest
from pydantic import ValidationError

from backend.agent_hub.schemas import DecisionRequest


def valid_context():
    return {
        "version": 1,
        "selection": {
            "kind": "river", "id": "river-ili",
            "canonical_entity_id": "river-ili", "label": "Или",
        },
        "basin_id": "BALKHASH_ALAKOL",
        "forecast": {
            "model_id": "gfs", "run_id": "gfs-20261020T00Z",
            "variable_id": "precipitation_rate", "valid_time": "2026-10-21T00:00:00Z",
        },
        "satellite_product_id": "sat_" + "1" * 24,
        "active_layer_ids": ["rivers", "forecast:precipitation_rate"],
    }


def test_decision_context_validates_every_identifier():
    request = DecisionRequest(question="Покажи состояние реки", water_context=valid_context())
    assert request.water_context.selection.canonical_entity_id == "river-ili"
    assert request.water_context.forecast.model_id == "gfs"


@pytest.mark.parametrize("field,value", [
    ("basin_id", "../../etc"),
    ("satellite_product_id", "https://evil.invalid/x"),
])
def test_decision_context_rejects_invalid_top_level_identifiers(field, value):
    context = valid_context()
    context[field] = value
    with pytest.raises(ValidationError):
        DecisionRequest(question="Покажи состояние реки", water_context=context)


def test_decision_context_rejects_credentials_and_debug_payloads():
    context = valid_context()
    context["api_key"] = "secret"
    with pytest.raises(ValidationError):
        DecisionRequest(question="Покажи состояние реки", water_context=context)
    context = valid_context()
    context["selection"]["debug"] = {"sql": "select *"}
    with pytest.raises(ValidationError):
        DecisionRequest(question="Покажи состояние реки", water_context=context)
