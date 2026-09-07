from backend.agent_hub.decision_pipeline import (
    DecisionPlanner,
    RetrievalPlanner,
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


class _SequenceRuntime:
    model = "test-model"
    provider = "test"

    def __init__(self, responses):
        self.responses = list(responses)

    def invoke(self, *args, **kwargs):
        return self.responses.pop(0), {"model": self.model}


def test_decision_planner_repairs_malformed_json_once():
    runtime = _SequenceRuntime(
        [
            "I will analyze the request.",
            '{"intent":"relationship_analysis","entities":["Шарын","Или"],'
            '"need_dwh":false,"need_graph":true}',
        ]
    )
    plan, meta = DecisionPlanner(runtime).plan(
        "Какие гидропосты связаны с рекой Шарын и рекой Или?"
    )
    assert plan["entities"] == ["Шарын", "Или"]
    assert meta["structured_output"]["status"] == "repaired"


def test_decision_planner_uses_safe_fallback_after_two_bad_responses():
    runtime = _SequenceRuntime(["not json", "still not json"])
    plan, meta = DecisionPlanner(runtime).plan(
        "Какие гидропосты связаны с рекой Шарын и рекой Или?"
    )
    assert plan["need_graph"] is True
    assert "Шарын" in plan["graph_search_terms"]
    assert "Или" in plan["graph_search_terms"]
    assert meta["structured_output"]["status"] == "deterministic_fallback"


def test_retrieval_planner_uses_graph_fallback_after_bad_json():
    runtime = _SequenceRuntime(["not json", "still not json"])
    demand = {
        "entities": ["Шарын", "Или"],
        "graph_search_terms": ["Sharyn River", "Ili River"],
    }
    plan, meta = RetrievalPlanner(runtime).plan(
        question="Связь Шарына и Или",
        demand=demand,
        catalog={"datasets": []},
        graph_vocabulary={"types": [], "predicates": []},
    )
    assert plan["sql_queries"] == []
    assert plan["sparql_queries"] == []
    assert "Шарын" in plan["graph_search_terms"]
    assert meta["structured_output"]["status"] == "deterministic_fallback"
