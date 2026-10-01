from backend.agent_hub.adaptive_evidence import (
    DecisionState,
    EvidenceRequirementAnalyzer,
    EvidenceSufficiencyController,
    EvidenceType,
    RequirementStatus,
    evidence_items_from_bundle,
)
from backend.agent_hub.decision_pipeline import (
    classify_semantic_intent,
    decompose_semantic_query,
    normalize_semantic_demand,
)


def _analyze(question: str):
    demand = normalize_semantic_demand(question, {})
    return demand, EvidenceRequirementAnalyzer().analyze(question, demand)["requirements"]


def test_overview_intent_does_not_require_relation_or_impact():
    demand, requirements = _analyze("Что можешь рассказать по водным ресурсам?")
    kinds = {item.type for item in requirements}
    assert demand["intent"] == "DOMAIN_OVERVIEW"
    assert EvidenceType.WATER_RESOURCE_DATA in kinds
    assert EvidenceType.HYDROLOGY_DATA in kinds
    assert EvidenceType.RELATION not in kinds
    assert EvidenceType.HYDROLOGICAL_IMPACT not in kinds


def test_required_intent_taxonomy_boundaries():
    cases = {
        "Как связаны ГЭС и уровень воды?": "RELATIONSHIP",
        "Каков импакт ГЭС на расход?": "IMPACT_ANALYSIS",
        "Вызывает ли работа ГЭС снижение расхода?": "CAUSAL_ANALYSIS",
        "Каков водный баланс бассейна?": "WATER_BALANCE",
        "Какие реки и водохранилища есть?": "RESOURCE_INVENTORY",
    }
    assert {query: classify_semantic_intent(query)["intent"] for query in cases} == cases


def test_production_russian_inflections_keep_semantic_intent():
    assert classify_semantic_intent(
        "Сравни расход воды выше и ниже ГЭС. Достаточно ли данных для вывода о влиянии ГЭС?"
    )["intent"] == "IMPACT_ANALYSIS"
    assert classify_semantic_intent(
        "Сделай анализ водных ресурсов на 2025 год"
    )["intent"] == "DOMAIN_OVERVIEW"
    demand, requirements = _analyze(
        "Есть ли связь между выработкой ГЭС и расходом воды? Покажи коэффициент корреляции."
    )
    assert demand["intent"] == "RELATIONSHIP"
    assert EvidenceType.STATISTICAL in {item.type for item in requirements}


def test_query_scenario_matrix_routes_user_operations_semantically():
    cases = {
        "Сделай анализ датасета": "DATASET_ANALYSIS",
        "Какие есть реки в бассене?": "RESOURCE_INVENTORY",
        "Какие озёра и водохранилища есть?": "RESOURCE_INVENTORY",
        "Найди гидропосты на реке Или": "STATION_DISCOVERY",
        "Покажи динамику расхода воды": "TEMPORAL_ANALYSIS",
        "Есть ли связь между ГЭС и расходом?": "RELATIONSHIP",
        "Каково влияние ГЭС на расход?": "IMPACT_ANALYSIS",
        "Вызывает ли ГЭС изменение уровня?": "CAUSAL_ANALYSIS",
        "Сравни расход выше и ниже ГЭС": "COMPARISON",
        "Каков водный баланс бассейна?": "WATER_BALANCE",
        "Покажи источники данных": "PROVENANCE",
        "Где объект находится на карте?": "SPATIAL_ANALYSIS",
    }
    assert {query: classify_semantic_intent(query)["intent"] for query in cases} == cases


def test_station_ranking_has_multi_intent_classification_and_explicit_subtasks():
    question = (
        "Найди гидропосты на реке Или. Выбери пост с наибольшим количеством "
        "наблюдений за 2024–2026 годы и покажи основную информацию."
    )
    classification = classify_semantic_intent(question)
    assert classification == {
        "intent": "STATION_DISCOVERY",
        "semantic_intents": [
            "STATION_DISCOVERY", "TEMPORAL_COVERAGE", "RANKING", "ENTITY_SUMMARY",
        ],
    }
    subtasks = decompose_semantic_query(question, classification)
    assert [item["id"] for item in subtasks] == ["S1", "S2", "S3", "S4", "S5", "S6"]


def test_hpp_hydrology_gap_is_not_misclassified_as_generic_relationship():
    question = "Чего не хватает для полноты картины связи между ГЭС и гидрологией?"
    classification = classify_semantic_intent(question)
    assert classification["intent"] == "EVIDENCE_GAP_ANALYSIS"
    assert classification["semantic_intents"] == ["EVIDENCE_GAP_ANALYSIS", "HPP_HYDROLOGY"]


def test_requirement_sets_differ_by_semantic_intent():
    requirement_sets = {
        classify_semantic_intent(query)["intent"]: {item.type for item in _analyze(query)[1]}
        for query in (
            "Что можешь рассказать по водным ресурсам?",
            "Как связаны ГЭС и уровень воды?",
            "Каков импакт ГЭС на расход?",
            "Каков водный баланс бассейна?",
            "Какие реки и водохранилища есть?",
        )
    }
    assert requirement_sets["DOMAIN_OVERVIEW"] != requirement_sets["RELATIONSHIP"]
    assert EvidenceType.HYDROLOGICAL_IMPACT in requirement_sets["IMPACT_ANALYSIS"]
    assert EvidenceType.FULL_WATER_BALANCE in requirement_sets["WATER_BALANCE"]
    assert EvidenceType.HYDROLOGY_DATA not in requirement_sets["RESOURCE_INVENTORY"]


def test_overview_can_answer_without_relation_evidence():
    _, requirements = _analyze("Что можешь рассказать по водным ресурсам?")
    bundle = {"dwh": {"sql_results": [{
        "name": "hydrology_inventory",
        "result": {"row_count": 1, "rows": [{
            "station_name": "Station A", "parameter_name": "water level"
        }]},
    }]}, "graph": {}}
    items = evidence_items_from_bundle(requirements, bundle)
    coverage = EvidenceSufficiencyController().evaluate(requirements, items)
    assert coverage.decision == DecisionState.ANSWER
    assert all(item.evidence_type != EvidenceType.RELATION for item in coverage.requirements)


def test_water_balance_preserves_satisfied_overview_and_explicit_balance_gap():
    _, requirements = _analyze("Каков водный баланс бассейна?")
    bundle = {"dwh": {"sql_results": [{
        "name": "hydrology_observations",
        "result": {"row_count": 1, "rows": [{
            "station_name": "Station A", "parameter_name": "discharge", "value_numeric": 12.0
        }]},
    }]}, "graph": {}}
    items = evidence_items_from_bundle(requirements, bundle)
    coverage = EvidenceSufficiencyController().evaluate(requirements, items)
    statuses = {item.evidence_type: item.status for item in coverage.requirements}
    assert statuses[EvidenceType.WATER_RESOURCE_DATA] == RequirementStatus.SATISFIED
    assert statuses[EvidenceType.HYDROLOGY_DATA] == RequirementStatus.SATISFIED
    assert statuses[EvidenceType.FULL_WATER_BALANCE] == RequirementStatus.MISSING
    assert coverage.decision == DecisionState.PARTIAL


def test_complete_balance_components_can_satisfy_balance_requirement():
    _, requirements = _analyze("Каков водный баланс бассейна?")
    components = [
        "precipitation", "inflow", "outflow", "evaporation",
        "withdrawal", "transfer", "storage_change",
    ]
    bundle = {"dwh": {"sql_results": [{
        "name": "water_balance_components",
        "result": {"row_count": len(components), "rows": [
            {"component": component, "value_numeric": index + 1.0}
            for index, component in enumerate(components)
        ]},
    }]}, "graph": {}}
    items = evidence_items_from_bundle(requirements, bundle)
    coverage = EvidenceSufficiencyController().evaluate(requirements, items)
    assert any(item.evidence_type == EvidenceType.FULL_WATER_BALANCE for item in items)
    assert coverage.decision == DecisionState.ANSWER
