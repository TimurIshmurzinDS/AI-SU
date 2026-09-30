import pytest

from backend.agent_hub.adaptive_evidence import (
    AdaptiveCrossStorePlanner,
    DecisionState,
    EpistemicType,
    EvidenceItem,
    EvidenceRequirement,
    EvidenceRequirementAnalyzer,
    EvidenceSufficiencyController,
    EvidenceType,
    RequirementStatus,
    StoreCapabilityRegistry,
    StoreType,
    TimeRange,
    UnavailableDocumentRetriever,
    apply_trace_metrics,
    as_json,
    evidence_items_from_bundle,
)
from backend.agent_hub.decision_pipeline import HybridRetriever, enforce_authoritative_decision


def _analyze(question, **demand):
    return EvidenceRequirementAnalyzer().analyze(question, demand)


@pytest.mark.parametrize(
    ("question", "demand", "expected_types", "expected_stores"),
    [
        (
            "На какой реке расположена Мойнакская ГЭС?",
            {"entities": ["Мойнакская ГЭС"], "need_graph": True, "need_dwh": False},
            {"ENTITY", "RELATION", "PROVENANCE"},
            ["graph"],
        ),
        (
            "Какие данные по выработке Мойнакской ГЭС есть за 2025 год?",
            {"entities": ["Мойнакская ГЭС"], "metrics": ["generation"], "need_dwh": True, "need_graph": False},
            {"ENTITY", "NUMERIC", "TEMPORAL", "PROVENANCE"},
            ["dwh"],
        ),
        (
            "На какой реке расположена Мойнакская ГЭС и какова ее выработка в 2025 году?",
            {"entities": ["Мойнакская ГЭС"], "metrics": ["generation"], "need_dwh": True, "need_graph": True},
            {"ENTITY", "RELATION", "NUMERIC", "TEMPORAL", "PROVENANCE"},
            ["graph", "dwh"],
        ),
        (
            "Какие гидропосты выше по речной сети имели наибольший расход воды в 2025 году?",
            {"entities": ["Мойнакская ГЭС"], "metrics": ["water_discharge"], "need_dwh": True, "need_graph": True},
            {"ENTITY", "TOPOLOGY", "NUMERIC", "TEMPORAL", "PROVENANCE"},
            ["graph", "dwh"],
        ),
        (
            "Покажи объект на карте и его координаты",
            {"entities": ["Капшагайская ГЭС"], "need_graph": True, "need_dwh": False},
            {"ENTITY", "SPATIAL", "PROVENANCE"},
            ["graph"],
        ),
        (
            "Найди документ-отчет об объекте",
            {"entities": ["Мойнакская ГЭС"], "need_graph": False, "need_dwh": False},
            {"ENTITY", "DOCUMENT", "PROVENANCE"},
            ["document"],
        ),
    ],
)
def test_scientific_route_cases(question, demand, expected_types, expected_stores):
    analysis = EvidenceRequirementAnalyzer().analyze(question, demand)
    requirements = analysis["requirements"]
    assert {item.type.value for item in requirements} == expected_types
    plan = AdaptiveCrossStorePlanner().plan(question, requirements)
    assert [step.store.value for step in plan.steps] == expected_stores


def test_cross_store_passes_graph_ids_to_dwh():
    analysis = _analyze(
        "На какой реке ГЭС и какова выработка в 2025 году?",
        entities=["Мойнакская ГЭС"], metrics=["generation"],
        need_graph=True, need_dwh=True,
    )
    plan = AdaptiveCrossStorePlanner().plan("cross", analysis["requirements"])
    assert plan.steps[1].depends_on == ("step-graph",)
    assert plan.steps[1].inputs["canonical_entity_ids"] == "$step-graph.canonical_entity_ids"


@pytest.mark.parametrize(
    "question",
    [
        "На какой реке расположена Мойнакская ГЭС и с какими водными объектами эта река связана в графе знаний?",
        "Какие гидрологические посты, связанные с речной сетью Мойнакской ГЭС, имеют данные по расходу воды за 2025 год, и какой из них показывает наибольшее значение?",
    ],
)
def test_validation_topology_context_keeps_relation_and_topology(question):
    analysis = EvidenceRequirementAnalyzer().analyze(
        question,
        {"entities": ["Мойнакская ГЭС"], "metrics": ["water_discharge"], "need_graph": True, "need_dwh": True},
    )
    types = {item.type for item in analysis["requirements"]}
    assert EvidenceType.RELATION in types
    assert EvidenceType.TOPOLOGY in types


@pytest.mark.parametrize(
    "question",
    [
        "Покажи цену Bitcoin в Алматы",
        "What is the Ethereum price?",
        "Кто выиграл футбол?",
        "Какая погода на Марсе?",
    ],
)
def test_ood_detection(question):
    assert EvidenceRequirementAnalyzer.is_out_of_domain(question)


@pytest.mark.parametrize(
    ("evidence_type", "preferred"),
    [
        (EvidenceType.ENTITY, (StoreType.GRAPH,)),
        (EvidenceType.RELATION, (StoreType.GRAPH,)),
        (EvidenceType.TOPOLOGY, (StoreType.GRAPH,)),
        (EvidenceType.NUMERIC, (StoreType.DWH,)),
        (EvidenceType.TEMPORAL, (StoreType.DWH,)),
        (EvidenceType.SPATIAL, (StoreType.GRAPH, StoreType.GIS)),
        (EvidenceType.DOCUMENT, (StoreType.DOCUMENT,)),
        (EvidenceType.PROVENANCE, (StoreType.DWH, StoreType.GRAPH)),
    ],
)
def test_store_registry(evidence_type, preferred):
    assert StoreCapabilityRegistry().capability(evidence_type).preferred == preferred


def test_document_adapter_is_an_explicit_non_fabricating_extension_point():
    adapter = UnavailableDocumentRetriever()
    requirement = EvidenceRequirement("r1", EvidenceType.DOCUMENT)
    assert adapter.configured is False
    assert adapter.search(question="report", requirement=requirement, limit=5) == []


def test_full_annual_period_is_not_satisfied_by_two_quarters():
    requirement = EvidenceRequirement(
        "r1", EvidenceType.TEMPORAL,
        period=TimeRange("2025-01-01", "2025-12-31"),
    )
    bundle = {
        "dwh": {"sql_results": [{
            "name": "quarters",
            "result": {"row_count": 2, "rows": [{"quarter": 1}, {"quarter": 2}]},
        }]},
        "graph": {},
    }
    items = evidence_items_from_bundle([requirement], bundle)
    coverage = EvidenceSufficiencyController().evaluate([requirement], items)
    assert coverage.requirements[0].status == RequirementStatus.PARTIAL
    assert coverage.decision == DecisionState.PARTIAL


def test_generic_observation_dates_mark_incomplete_requested_interval_partial():
    requirement = EvidenceRequirement(
        "r1", EvidenceType.TEMPORAL,
        period=TimeRange("2025-01-01", "2025-12-31"),
    )
    bundle = {"dwh": {"sql_results": [{
        "name": "discharge",
        "result": {"row_count": 2, "rows": [
            {"observation_date": "2025-04-01", "value_numeric": 24.9},
            {"observation_date": "2025-05-28", "value_numeric": 38.9},
        ]},
    }]}, "graph": {}}
    items = evidence_items_from_bundle([requirement], bundle)
    coverage = EvidenceSufficiencyController().evaluate([requirement], items)
    assert items[0].time_range == TimeRange("2025-04-01", "2025-05-28")
    assert coverage.requirements[0].status == RequirementStatus.PARTIAL
    assert coverage.decision == DecisionState.PARTIAL


def test_one_payload_can_bind_multiple_requirements_without_duplication():
    requirements = [
        EvidenceRequirement("r1", EvidenceType.ENTITY),
        EvidenceRequirement("r2", EvidenceType.NUMERIC),
        EvidenceRequirement("r3", EvidenceType.PROVENANCE),
    ]
    bundle = {"dwh": {"sql_results": [{
        "name": "one_query",
        "result": {"row_count": 1, "rows": [{"entity_id": "ent_1", "value_numeric": 4.2}]},
    }]}, "graph": {}}
    items = evidence_items_from_bundle(requirements, bundle)
    coverage = EvidenceSufficiencyController().evaluate(requirements, items)
    assert len(items) == 1
    assert items[0].requirement_ids == ("r1", "r2", "r3")
    assert all(item.evidence_ids == ("ev-1",) for item in coverage.requirements)


def test_backend_partial_cannot_be_overridden_by_llm_abstain_text():
    report = enforce_authoritative_decision("**ABSTAIN**\n\nНет строк.", DecisionState.PARTIAL)
    assert "ABSTAIN" not in report
    assert "authoritative-decision" not in report
    assert "Backend decision" not in report
    assert report == "Нет строк."


def test_missing_is_not_zero_and_yields_partial():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    coverage = EvidenceSufficiencyController().evaluate([requirement], [])
    assert coverage.requirements[0].status == RequirementStatus.MISSING
    assert coverage.decision == DecisionState.PARTIAL


def test_retrieve_more_only_when_a_missing_requirement_is_retrievable():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    coverage = EvidenceSufficiencyController().evaluate(
        [requirement], [], retrievable_missing={"r1"},
    )
    assert coverage.decision == DecisionState.RETRIEVE_MORE


def test_all_mandatory_evidence_yields_answer():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    item = EvidenceItem(
        "ev-1", "r1", StoreType.DWH, EvidenceType.NUMERIC,
        EpistemicType.DIRECT, value=12,
    )
    coverage = EvidenceSufficiencyController().evaluate([requirement], [item])
    assert coverage.decision == DecisionState.ANSWER


def test_ood_yields_abstain_without_using_missing_as_ood():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    coverage = EvidenceSufficiencyController().evaluate(
        [requirement], [], out_of_domain=True,
    )
    assert coverage.decision == DecisionState.ABSTAIN


def test_typed_models_are_json_serializable():
    requirement = EvidenceRequirement(
        "r1", EvidenceType.TEMPORAL,
        period=TimeRange("2025-01-01", "2025-12-31"),
    )
    payload = as_json(requirement)
    assert payload["type"] == "TEMPORAL"
    assert payload["period"]["start"] == "2025-01-01"


def test_plan_has_bounded_loop_limits_and_signature_memory():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    plan = AdaptiveCrossStorePlanner().plan("generation", [requirement])
    assert plan.max_steps == 8
    assert plan.max_sql_calls == 4
    assert plan.max_sparql_calls == 3
    assert plan.max_document_searches == 2
    assert plan.timeout_ms == 30_000
    assert plan.visited_signatures == []


def test_execution_trace_populates_retrieval_step_metrics():
    requirements = [EvidenceRequirement("r1", EvidenceType.NUMERIC)]
    plan = AdaptiveCrossStorePlanner().plan("generation", requirements)
    bundle = {
        "dwh": {"sql_results": [{"name": "q", "result": {"row_count": 1, "rows": [{"value": 1}]}}]},
        "graph": {},
        "retrieval_metrics": {"execution_trace": [
            {"store": "dwh", "operation": "q", "latency_ms": 17, "records_retrieved": 1, "status": "COMPLETED"},
        ]},
    }
    items = evidence_items_from_bundle(requirements, bundle)
    apply_trace_metrics(plan, bundle, items)
    step = plan.steps[0]
    assert (step.latency_ms, step.records_retrieved, step.evidence_count, step.call_count) == (17, 1, 1, 1)
    assert step.status.value == "COMPLETED"


def test_evidence_lineage_is_backend_assigned():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    bundle = {
        "dwh": {"sql_results": [{
            "name": "generation_2025",
            "result": {"row_count": 1, "rows": [{"value": 10, "unit": None}]},
        }]},
        "graph": {},
    }
    item = evidence_items_from_bundle([requirement], bundle)[0]
    assert item.evidence_id == "ev-1"
    assert item.source_id == "generation_2025"
    assert item.epistemic_type == EpistemicType.DIRECT
    assert item.unit is None


def test_dwh_can_satisfy_entity_requirement_without_unnecessary_graph_call():
    requirement = EvidenceRequirement("r1", EvidenceType.ENTITY)
    bundle = {
        "dwh": {"sql_results": [{
            "name": "facility_generation",
            "result": {"row_count": 1, "rows": [{"station_entity_id": "ent-1", "station_name": "Moynak"}]},
        }]},
        "graph": {"search_results": []},
    }
    items = evidence_items_from_bundle([requirement], bundle)
    assert len(items) == 1
    assert items[0].store == StoreType.DWH


def test_no_graph_step_for_dwh_only_case():
    analysis = _analyze(
        "Выработка за 2025 год",
        metrics=["generation"], need_dwh=True, need_graph=False,
    )
    plan = AdaptiveCrossStorePlanner().plan("dwh", analysis["requirements"])
    assert all(step.store != StoreType.GRAPH for step in plan.steps)


def test_no_dwh_step_for_kg_only_case():
    analysis = _analyze(
        "На какой реке расположен объект?",
        entities=["Мойнакская ГЭС"], need_dwh=False, need_graph=True,
    )
    plan = AdaptiveCrossStorePlanner().plan("kg", analysis["requirements"])
    assert all(step.store != StoreType.DWH for step in plan.steps)


def test_hybrid_retriever_resolves_graph_before_sql_planning(monkeypatch):
    import backend.agent_hub.decision_pipeline as pipeline_module

    calls = []

    class Planner:
        def plan(self, **kwargs):
            calls.append("plan")
            assert kwargs["demand"]["canonical_entity_ids"] == [
                "ent_7c4a2757383a577a86a6c6ec538a3570"
            ]
            assert kwargs["demand"]["identity_resolution"]["status"] == "RESOLVED"
            return {
                "selected_datasets": [], "sql_queries": [],
                "graph_search_terms": [], "sparql_queries": [],
            }, {}

    monkeypatch.setattr(pipeline_module, "data_catalog", lambda **kwargs: {"database": "test", "dataset_count": 0, "datasets": []})
    monkeypatch.setattr(pipeline_module, "graph_schema", lambda: {"types": [], "predicates": []})
    iri = "https://aiforenergy.kz/id/entity/ent_7c4a2757383a577a86a6c6ec538a3570"
    monkeypatch.setattr(pipeline_module, "search_graph", lambda term, limit: calls.append("graph") or {"row_count": 1, "rows": [{"subject": iri}]})
    monkeypatch.setattr(pipeline_module, "graph_neighborhood", lambda value, **kwargs: {
        "iri": value, "row_count": 1,
        "rows": [{"subject": value, "predicate": "http://www.w3.org/1999/02/22-rdf-syntax-ns#type", "object": "https://aiforenergy.kz/ontology/HydropowerPlant"}],
    })
    monkeypatch.setattr(pipeline_module, "run_readonly_sql", lambda *args, **kwargs: {
        "row_count": 1, "rows": [{
            "entity_id": "ent_7c4a2757383a577a86a6c6ec538a3570",
            "facility_type": "hydropower_plant", "source_type": "hydropower", "gem_location_id": "GEM-1",
        }],
    })
    monkeypatch.setattr(pipeline_module, "source_coverage", lambda: {})
    monkeypatch.setattr(pipeline_module, "platform_snapshot", lambda: {})

    HybridRetriever(Planner()).retrieve(
        question="river and generation",
        demand={"entities": ["Moynak"], "need_graph": True, "need_dwh": True},
    )
    assert calls[:2] == ["graph", "plan"]


def test_graph_name_or_organization_cannot_create_dwh_bridge(monkeypatch):
    import backend.agent_hub.decision_pipeline as pipeline_module

    class Planner:
        def plan(self, **kwargs):
            assert kwargs["demand"]["canonical_entity_ids"] == []
            assert kwargs["demand"]["identity_resolution"]["status"] == "NOT_APPLICABLE"
            return {"selected_datasets": [], "sql_queries": [], "graph_search_terms": [], "sparql_queries": []}, {}

    iri = "https://aiforenergy.kz/id/entity/ent_e9a374f3ef005598b21ea1fbc5060d4c"
    monkeypatch.setattr(pipeline_module, "data_catalog", lambda **kwargs: {"database": "test", "dataset_count": 0, "datasets": []})
    monkeypatch.setattr(pipeline_module, "graph_schema", lambda: {"types": [], "predicates": []})
    monkeypatch.setattr(pipeline_module, "search_graph", lambda *args, **kwargs: {"row_count": 1, "rows": [{"subject": iri, "label": "Moynak HPP"}]})
    monkeypatch.setattr(pipeline_module, "graph_neighborhood", lambda value, **kwargs: {"iri": value, "row_count": 1, "rows": [{"subject": value, "predicate": "rdf:type", "object": "Organization"}]})
    monkeypatch.setattr(pipeline_module, "run_readonly_sql", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("no bridge SQL for Organization")))
    monkeypatch.setattr(pipeline_module, "source_coverage", lambda: {})
    monkeypatch.setattr(pipeline_module, "platform_snapshot", lambda: {})
    HybridRetriever(Planner()).retrieve(question="Moynak", demand={"entities": ["Moynak"], "need_graph": True, "need_dwh": True})


def test_hybrid_retriever_can_pass_dwh_entity_iri_to_graph(monkeypatch):
    import backend.agent_hub.decision_pipeline as pipeline_module

    neighborhoods = []

    class Planner:
        def plan(self, **kwargs):
            return {
                "selected_datasets": [],
                "sql_queries": [{"name": "entity", "sql": "SELECT 1", "limit": 1}],
                "graph_search_terms": [], "sparql_queries": [],
            }, {}

    monkeypatch.setattr(pipeline_module, "data_catalog", lambda **kwargs: {"database": "test", "dataset_count": 0, "datasets": []})
    monkeypatch.setattr(pipeline_module, "graph_schema", lambda: {"types": [], "predicates": []})
    monkeypatch.setattr(pipeline_module, "search_graph", lambda term, limit: {"row_count": 0, "rows": []})
    monkeypatch.setattr(pipeline_module, "run_readonly_sql", lambda *args, **kwargs: {"row_count": 1, "rows": [{"entity_id": "https://aiforenergy.kz/entity/from-dwh"}]})
    monkeypatch.setattr(pipeline_module, "graph_neighborhood", lambda iri, **kwargs: neighborhoods.append(iri) or {"iri": iri, "row_count": 1, "rows": [{}]})
    monkeypatch.setattr(pipeline_module, "source_coverage", lambda: {})
    monkeypatch.setattr(pipeline_module, "platform_snapshot", lambda: {})

    HybridRetriever(Planner()).retrieve(
        question="DWH to KG",
        demand={"entities": [], "need_graph": True, "need_dwh": True},
    )
    assert neighborhoods == ["https://aiforenergy.kz/entity/from-dwh"]


def test_duplicate_sql_signatures_are_executed_once(monkeypatch):
    import backend.agent_hub.decision_pipeline as pipeline_module

    calls = []
    monkeypatch.setattr(
        pipeline_module,
        "run_readonly_sql",
        lambda sql, **kwargs: calls.append(sql) or {"row_count": 1, "rows": [{}]},
    )
    retriever = HybridRetriever(retrieval_planner=None)
    successes, failures = retriever._execute_sql_batch(
        [
            {"name": "a", "sql": "SELECT 1"},
            {"name": "b", "sql": "  select   1  "},
        ],
        set(),
    )
    assert len(successes) == 1
    assert failures == []
    assert len(calls) == 1
