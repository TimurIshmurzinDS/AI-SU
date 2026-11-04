from __future__ import annotations

from types import SimpleNamespace
import json

import pytest

from backend.agent_hub.adaptive_evidence import DecisionState
from backend.agent_hub.ai_su_local import (
    AiSuEvidenceSynthesizer,
    _unit_answer_guard,
    deterministic_fallback_report,
)
from backend.agent_hub.decision_pipeline import (
    DecisionPipeline,
    DeterministicRetrievalPlanner,
)
from backend.agent_hub.providers import provider_status
from backend.agent_hub.schemas import DecisionRequest


def _evidence() -> dict:
    return {
        "adaptive_evidence": {
            "evidence_items": [
                {
                    "evidence_id": "ev_1234567890abcdef",
                    "requirement_id": "r1",
                    "store": "dwh",
                    "evidence_type": "NUMERIC",
                    "epistemic_type": "OBSERVED",
                    "value": {"value": 42, "unit": "m3/s"},
                    "source_id": "kazhydromet",
                }
            ],
            "requirements": [],
            "coverage": {"decision": "PARTIAL"},
            "computations": [],
            "conflicts": [],
            "quality_profiles": [],
        },
        "validation": {},
    }


def test_backend_decision_overrides_local_model(monkeypatch):
    responses = iter([{
        "text": '{"decision":"SATISFIED","answer":"Расход равен 42 m3/s.","evidence_refs":["E1"],"unsupported_claims":[]}',
        "model": "AI-Su",
    }])

    def fake_post(*args, **kwargs):
        body = next(responses)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    report, meta = AiSuEvidenceSynthesizer().synthesize(
        question="Каков расход?",
        evidence=_evidence(),
        authoritative_decision=DecisionState.PARTIAL,
    )

    assert "authoritative-decision:PARTIAL" in report
    assert meta["model_decision"] == "SATISFIED"
    assert meta["authoritative_decision"] == "INSUFFICIENT"
    assert meta["decision_overridden_by_backend"] is True
    assert meta["validated_evidence_refs"] == ["E1"]


def test_invalid_schema_gets_one_strict_retry(monkeypatch):
    responses = iter([
        {"text": "not json"},
        {"text": '{"decision":"INSUFFICIENT","answer":"Недостаточно данных.","evidence_refs":[],"unsupported_claims":["TEMPORAL_GAP"]}'},
    ])
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(kwargs["json"])
        body = next(responses)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    _, meta = AiSuEvidenceSynthesizer().synthesize(
        question="Есть ли данные?",
        evidence=_evidence(),
        authoritative_decision=DecisionState.PARTIAL,
    )

    assert len(calls) == 2
    assert "STRICT FORMAT RETRY" in calls[1]["messages"][-1]["content"]
    assert meta["schema_retry_used"] is True


def test_local_pipeline_uses_no_anthropic_planner():
    pipeline = DecisionPipeline(
        synthesis_provider="ai_su_local",
    )

    assert isinstance(pipeline.retrieval_planner, DeterministicRetrievalPlanner)
    assert pipeline.runtime.provider == "backend"
    assert pipeline.runtime.model == "deterministic-local-planner"


def test_decision_agent_exposes_only_ai_su_local_even_with_stale_claude_flag(monkeypatch):
    monkeypatch.setenv("ENABLE_CLAUDE_MODEL", "true")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "stale-secret")
    monkeypatch.setenv("CLAUDE_MODEL", "stale-model")
    monkeypatch.setattr("backend.agent_hub.ai_su_local.local_status", lambda: {
        "configured": True, "available": True, "model": "aisu-local",
    })

    status = provider_status()

    assert status["decision_models"]["default"] == "ai_su_local"
    assert [item["id"] for item in status["decision_models"]["options"]] == ["ai_su_local"]
    assert status["decision_agent"]["provider"] == "ai_su_local"
    assert DecisionRequest(question="Проанализируй данные").model_provider == "ai_su_local"


def test_deterministic_units_plan_queries_generation_and_hydrology_units():
    plan, meta = DeterministicRetrievalPlanner().plan(
        question="Какие единицы измерения используются в данных о выработке ГЭС и расходе воды?",
        demand={"need_dwh": True, "need_graph": True, "entities": [], "graph_search_terms": []},
        catalog={},
        graph_vocabulary={},
    )

    names = {item["name"] for item in plan["sql_queries"]}
    assert names == {"generation_units", "hydrology_units"}
    assert meta["mode"] == "deterministic_local_retrieval"


def test_unit_answer_guard_keeps_generation_and_discharge_distinct():
    answer = _unit_answer_guard(
        "Какие единицы измерения используются для выработки и расхода?",
        {
            "evidence_items": [
                {"value": {"rows": [{
                    "generation_unit": None,
                    "unit_status": "UNSPECIFIED_IN_SOURCE",
                    "fact_count": 172,
                    "period_start_year": 2024,
                    "period_end_year": 2026,
                }]}},
                {"value": {"rows": [{
                    "parameter_name": "discharge",
                    "unit": "m3/s",
                    "observation_count": 5724,
                    "period_start": "2024-03-04",
                    "period_end": "2026-09-07",
                }]}},
            ]
        },
    )

    assert answer is not None
    assert "Выработка ГЭС" in answer
    assert "UNSPECIFIED_IN_SOURCE" in answer
    assert "Расход воды: m3/s" in answer


def test_analytical_local_answer_is_not_rejected_by_short_training_envelope(monkeypatch):
    answer = (
        "Подтверждённый расход составляет 42 m3/s. Это характеристика потока в пределах "
        "переданных наблюдений, а не оценка запаса воды во всём бассейне.\n\n"
        "Из этого значения нельзя установить рост или снижение расхода: в данных нет "
        "сопоставимого предыдущего периода. Также нельзя вычислить потерю объёма озера "
        "без дополнительных измерений и проверенной зависимости между уровнем и объёмом.\n\n"
        "Для анализа динамики необходим временной ряд с датами, единицами измерения "
        "и сопоставимым охватом постов. До его получения вывод остаётся частичным."
    )
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(kwargs["json"])
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"text": json.dumps({
            "decision": "INSUFFICIENT", "answer": answer, "evidence_refs": ["E1"],
            "unsupported_claims": ["Нет сопоставимого предыдущего периода."]}, ensure_ascii=False)})

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    report, meta = AiSuEvidenceSynthesizer().synthesize(question="Проанализируй расход и ограничения.",
        evidence=_evidence(), authoritative_decision=DecisionState.PARTIAL)
    assert answer in report
    assert meta["schema_retry_used"] is False
    assert len(calls) == 1
    assert calls[0]["max_new_tokens"] == 512  # Actual installed serving ceiling.
    assert meta["validated_evidence_refs"] == ["E1"]


def test_longer_local_answer_still_rejects_unknown_evidence_alias(monkeypatch):
    answer = " ".join(["Подтверждённых данных для полного вывода недостаточно."] * 9)
    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", lambda *a, **k:
        SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"text": json.dumps({
            "decision": "INSUFFICIENT", "answer": answer, "evidence_refs": ["E999"], "unsupported_claims": []})}))
    with pytest.raises(ValueError, match="ALIAS_VIOLATION"):
        AiSuEvidenceSynthesizer().synthesize(question="Проанализируй.", evidence=_evidence(),
                                            authoritative_decision=DecisionState.PARTIAL)


def test_three_comparable_periods_reach_local_model_without_dropping_last_year(monkeypatch):
    evidence = _evidence()
    evidence["adaptive_evidence"]["evidence_items"][0]["value"] = {"row_count": 3, "rows": [
        {"month": "2024-05", "area_km2": 100}, {"month": "2025-05", "area_km2": 105},
        {"month": "2026-05", "area_km2": 102}]}
    sent = []

    def fake_post(*args, **kwargs):
        sent.append(kwargs["json"])
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"text":
            '{"decision":"INSUFFICIENT","answer":"Оценки предварительные.","evidence_refs":["E1"],"unsupported_claims":[]}'})

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    AiSuEvidenceSynthesizer().synthesize(question="Сравни май за три года.", evidence=evidence,
                                        authoritative_decision=DecisionState.PARTIAL)
    payload = sent[0]["messages"][-1]["content"]
    assert '"month": "2026-05"' in payload
    assert '"area_km2": 102' in payload


def test_backend_computed_changes_are_available_for_analysis(monkeypatch):
    evidence = _evidence()
    evidence["adaptive_evidence"]["computations"] = [{"computation_id": "cmp_example",
        "change_km2": -3, "from": "2025-05", "to": "2026-05", "causal_attribution": False}]
    sent = []

    def fake_post(*args, **kwargs):
        sent.append(kwargs["json"])
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"text":
            '{"decision":"INSUFFICIENT","answer":"Разница предварительная.","evidence_refs":["E1"],"unsupported_claims":[]}'})

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    AiSuEvidenceSynthesizer().synthesize(question="Объясни изменение.", evidence=evidence,
                                        authoritative_decision=DecisionState.PARTIAL)
    payload = sent[0]["messages"][-1]["content"]
    assert '"change_km2": -3' in payload
    assert "cmp_example" not in payload


def test_local_request_uses_decision_analysis_contract_v3(monkeypatch):
    sent = []

    def fake_post(*args, **kwargs):
        sent.append(kwargs["json"])
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"text":
            '{"decision":"INSUFFICIENT","answer":"Данных достаточно только для ограниченного вывода.","evidence_refs":["E1"],"unsupported_claims":[]}'} )

    monkeypatch.setattr("backend.agent_hub.ai_su_local.httpx.post", fake_post)
    _, meta = AiSuEvidenceSynthesizer().synthesize(
        question="Проанализируй изменение площади.",
        evidence=_evidence(),
        authoritative_decision=DecisionState.PARTIAL,
    )

    assert meta["prompt_version"] == "grounded-decision-analysis/v3"
    system = sent[0]["messages"][0]["content"]
    assert "Start with the direct conclusion" in system
    assert "Do not turn the answer into a row list" in system
    assert "surface area, water level, volume, discharge" in system


def test_deterministic_fallback_returns_analysis_instead_of_row_dump():
    evidence = _evidence()
    evidence["adaptive_evidence"]["evidence_items"][0]["value"] = {
        "row_count": 3,
        "rows": [
            {"month": "2024-05", "area_km2": 100},
            {"month": "2025-05", "area_km2": 105},
            {"month": "2026-05", "area_km2": 102},
        ],
    }
    evidence["adaptive_evidence"]["computations"] = [{
        "computation_id": "cmp_example",
        "from": "2025-05",
        "to": "2026-05",
        "change_km2": -3,
        "change_percent": -2.857,
        "causal_attribution": False,
    }]

    report = deterministic_fallback_report(
        "Как изменилась площадь?",
        evidence,
        DecisionState.PARTIAL,
        failure="JSONDecodeError",
    )

    assert "# Аналитический вывод" in report
    assert "2025-05" in report and "2026-05" in report
    assert "−3 км²" in report and "−2,857%" in report
    assert "не устанавливает причину" in report
    assert "Доступные факты" not in report
    assert "- month:" not in report
