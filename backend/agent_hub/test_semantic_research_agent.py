from __future__ import annotations

import json

import pytest

from backend.agent_hub.semantic_catalog import CATALOG, OPERATIONS, catalog_manifest
from backend.agent_hub.semantic_planner import (
    PlanValidationError,
    _normalize_payload,
    plan_with_local_llm,
    validate_plan,
)
from backend.agent_hub.semantic_query_engine import (
    QueryFrame,
    Subtask,
    TaskResult,
    _answer_body,
    _internal_tasks,
    _postcondition,
)
from backend.agent_hub.semantic_similarity import cosine_rank
from backend.agent_hub.decision_pipeline import _ili_discharge_dynamics_summary


def test_catalog_is_machine_readable_and_read_only_by_construction():
    manifest = catalog_manifest()
    assert {"LIST", "RELATION", "IMPACT_ANALYSIS", "UNIT"} <= OPERATIONS
    assert "hydrological_station" in manifest["concepts"]
    assert "vw_hydropost_observations" in CATALOG["hydrological_station"].authoritative_sources
    assert all("UPDATE" not in item.operations for item in CATALOG.values())


def test_validator_rejects_hallucinated_metric():
    with pytest.raises(PlanValidationError, match="INVALID_METRIC"):
        validate_plan(
            {
                "in_domain": True,
                "domain": ["river"],
                "subtasks": [{"id": "S1", "operation": "RANK", "subject": "river", "metric": "river_happiness"}],
            },
            raw_output="{}",
            provider="test",
        )


def test_registry_normalizer_repairs_unit_subject_without_phrase_handler():
    normalized = _normalize_payload({
        "in_domain": True,
        "domain": ["generation"],
        "subtasks": [
            {"id": "S1", "operation": "UNIT", "subject": "hpp_hydrology", "metric": "generation"},
            {"id": "S2", "operation": "UNIT", "subject": "hydrological_station", "metric": "discharge"},
        ],
    })
    assert normalized["subtasks"][0]["subject"] == "generation"
    assert normalized["subtasks"][1]["subject"] == "hydrology_observation"


def test_local_llm_planner_is_two_stage_and_validated(monkeypatch):
    outputs = iter([
        {"operations": ["LIST", "RANK"], "subjects": ["hydrological_station", "river"], "metrics": ["observation_count"]},
        {
            "in_domain": True,
            "domain": ["hydrological_station", "river"],
            "entities": [{"surface": "Или", "type_hint": "river"}],
            "time_range": {"start": "2024-01-01", "end": "2026-12-31"},
            "subtasks": [
                {"id": "S1", "operation": "LIST", "subject": "hydrological_station",
                 "filters": [{"field": "river", "operator": "=", "value": "Или"}]},
                {"id": "S2", "operation": "RANK", "subject": "hydrological_station",
                 "metric": "observation_count", "order": "DESC", "limit": 1},
            ],
        },
    ])

    def fake_invoke(*_args, **_kwargs):
        return json.dumps(next(outputs), ensure_ascii=False), {"model": "test"}

    monkeypatch.setattr("backend.agent_hub.semantic_planner._invoke", fake_invoke)
    plan, meta = plan_with_local_llm(
        "Найди гидропосты на реке Или и выбери лидер за 2024–2026"
    )
    assert [task.operation for task in plan.subtasks] == ["LIST", "RANK"]
    assert plan.subtasks[1].metric == "observation_count"
    assert plan.time_range == {"start": "2024-01-01", "end": "2026-12-31"}
    assert meta["contract"] == "semantic-plan-v1"


def test_multi_intent_routes_are_compositional():
    class Planned:
        def __init__(self, task_id, operation, subject, metric=None):
            self.id, self.operation, self.subject, self.metric = task_id, operation, subject, metric
            self.relation, self.filters, self.time_range, self.limit = None, (), None, None

    tasks, unresolved = _internal_tasks([
        Planned("S1", "LIST", "hpp"),
        Planned("S2", "MAX", "hpp", "capacity"),
        Planned("S3", "COMPARE", "generation", "generation"),
    ])
    assert not unresolved
    assert [task.semantic_type for task in tasks] == [
        "HPP_LIST", "HPP_CAPACITY_RANKING", "QUARTERLY_GENERATION_COMPARISON",
    ]


def test_retrieval_contract_and_answer_first_fallback():
    result = TaskResult(
        "S1", "SUCCESS", "HPP_RIVER_RELATIONS",
        [{"hpp": "Kapshagay", "river": "Ile"}], 1,
        {"pair_count": 1}, [], ["vw_hydropower_topology"],
        {"headline": "Подтверждена одна связь.", "bullets": ["Kapshagay → Ile"], "limitations": []},
    )
    public = result.to_dict()
    assert public["facts"] and "rows" not in public
    assert public["error"] is None
    report = _answer_body([result], None)
    assert report.startswith("# Ответ")
    assert "Evidence" not in report and "Достаточность" not in report
    assert _postcondition(Subtask("S1", "HPP_RIVER_RELATIONS", "RELATION", "hpp"), result)["passed"]


def test_cosine_index_is_candidate_ranking_not_identity():
    hits = cosine_rank("Или", ["Иле", "Шилик", "Каратал"], threshold=0.0)
    assert hits[0].value == "Иле"
    assert 0.0 <= hits[0].cosine_score <= 1.0


def test_natural_ili_discharge_change_question_has_deterministic_fallback(monkeypatch):
    monkeypatch.setattr(
        "backend.agent_hub.decision_pipeline.run_readonly_sql",
        lambda *_args, **_kwargs: {
            "row_count": 1,
            "rows": [{
                "month_start": "2024-01-01",
                "unit": "m3/s",
                "observation_count": 31,
                "station_count": 1,
                "average_discharge": 420.0,
                "minimum_discharge": 390.0,
                "maximum_discharge": 450.0,
            }],
        },
    )
    result = _ili_discharge_dynamics_summary(
        "как менялся расход воды в Или за 3 года (2024-2026)"
    )
    assert result is not None
    assert result["metadata"]["retrieval"] == "deterministic_ili_discharge_dynamics"
    assert "420.0" in result["report"]
