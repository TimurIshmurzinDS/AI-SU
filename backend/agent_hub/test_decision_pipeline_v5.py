from backend.agent_hub.decision_pipeline import (
    DecisionPipeline,
    _dedupe,
    _extract_json_object,
    _valid_http_iri,
    out_of_scope_object,
)


def test_extract_json_strict():
    payload = _extract_json_object(
        '{"intent":"timeseries_analysis","need_dwh":true}'
    )
    assert payload["intent"] == "timeseries_analysis"


def test_extract_json_from_fence():
    payload = _extract_json_object(
        '```json\n{"need_graph": true}\n```'
    )
    assert payload["need_graph"] is True


def test_dedupe_is_stable():
    assert _dedupe(
        [
            "Ili River",
            "ili river",
            "Kapshagay",
            "",
        ]
    ) == [
        "Ili River",
        "Kapshagay",
    ]


def test_http_iri_validation():
    assert _valid_http_iri(
        "https://aiforenergy.kz/entity/1"
    )
    assert not _valid_http_iri(
        "not-an-iri"
    )


def test_out_of_scope_water_objects_are_rejected_deterministically():
    assert out_of_scope_object("Assess Irtysh River inflow") == "Irtysh"
    assert out_of_scope_object("Что происходит на Сырдарье?") is not None
    assert out_of_scope_object("Прогноз для реки Есиль") is not None
    assert out_of_scope_object("Tobol reservoir status") == "Tobol"
    assert out_of_scope_object("Баланс воды реки Или") is None


def test_out_of_scope_request_skips_llm_and_retrieval():
    class RuntimeThatMustNotRun:
        model = "test-model"
        provider = "test"

        def invoke(self, *args, **kwargs):
            raise AssertionError("LLM must not be called for an out-of-scope object")

    result = DecisionPipeline(runtime=RuntimeThatMustNotRun()).run(
        "Assess the Irtysh River"
    )
    assert result["metadata"]["retrieval_skipped"] is True
    assert result["metadata"]["synthesis_skipped"] is True
    assert result["evidence"]["scope"]["domain"] == "Ile-Balkhash Basin"
