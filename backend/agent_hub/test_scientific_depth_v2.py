from backend.agent_hub.adaptive_evidence import (
    ConflictType, DecisionState, EpistemicType, EvidenceItem,
    EvidenceRequirement, EvidenceSufficiencyController, EvidenceType,
    RequirementStatus, StoreType, SupportStatus, TimeRange,
    compute_aggregate, detect_evidence_conflicts, quality_profiles_from_bundle,
    validate_claims,
)
from backend.agent_hub.decision_pipeline import DecisionPipeline


def direct(identifier: str, value: float, *, valid_from=None, valid_to=None, unit="m3/s"):
    return EvidenceItem(
        identifier, "r1", StoreType.DWH, EvidenceType.NUMERIC,
        EpistemicType.DIRECT, canonical_entity_id="station-1", value=value,
        unit=unit, valid_from=valid_from, valid_to=valid_to,
        metadata={"parameter": "discharge"},
    )


def test_claim_ids_are_backend_validated_and_unknown_ids_rejected():
    evidence = [direct("ev-1", 55.6)]
    claims, errors = validate_claims([
        {"text": "Доступное наблюдение 55.6", "epistemic_type": "DIRECT", "evidence_ids": ["ev-1", "ev-hallucinated"]},
        {"text": "Годовой максимум", "epistemic_type": "DIRECT", "evidence_ids": []},
    ], evidence)
    assert claims[0].evidence_ids == ("ev-1",)
    assert claims[0].support_status == SupportStatus.PARTIALLY_SUPPORTED
    assert claims[1].support_status == SupportStatus.UNSUPPORTED
    assert any("ev-hallucinated" in error for error in errors)
    absent, absent_errors = validate_claims(
        [{"text": "Выдуманный claim", "evidence_ids": ["ev-1"]}],
        evidence, report_text="В отчёте другое утверждение.",
    )
    assert absent == [] and any("not found" in error for error in absent_errors)


def test_deterministic_computation_and_lineage():
    rows = [(direct("ev-1", 24.9), 24.9), (direct("ev-2", 55.6), 55.6)]
    results = {operation: compute_aggregate(operation, rows, unit="m3/s", time_scope=TimeRange("2025-04-01", "2025-05-28")) for operation in ("COUNT", "SUM", "MIN", "MAX", "MEAN")}
    assert results["MAX"].output_value == 55.6
    assert results["MAX"].input_evidence_ids == ("ev-1", "ev-2")
    assert results["MAX"].deterministic is True
    assert results["COUNT"].output_value == 2 and results["COUNT"].unit is None
    assert results["MIN"].output_value == 24.9
    claims, errors = validate_claims([{
        "text": "Максимум среди доступных наблюдений 55.6 m3/s",
        "epistemic_type": "COMPUTED", "evidence_ids": ["ev-1", "ev-2"],
        "computation_id": results["MAX"].computation_id,
    }], [item for item, _ in rows], [results["MAX"]])
    assert not errors
    assert claims[0].computation_id == results["MAX"].computation_id


def test_unresolved_value_conflict_prevents_confident_answer():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    items = [direct("ev-1", 10), direct("ev-2", 12)]
    conflicts = detect_evidence_conflicts([requirement], items)
    assert len(conflicts) == 1
    assert conflicts[0].conflict_type == ConflictType.VALUE_CONFLICT
    coverage = EvidenceSufficiencyController().evaluate([requirement], items, conflicts=conflicts)
    assert coverage.requirements[0].status == RequirementStatus.CONFLICTING
    assert coverage.decision == DecisionState.PARTIAL
    claims, _ = validate_claims([{"text": "Расход равен 10", "epistemic_type": "DIRECT", "evidence_ids": ["ev-1"]}], items, conflicts=conflicts)
    assert claims[0].support_status == SupportStatus.CONFLICTING


def test_nonoverlapping_valid_periods_are_not_conflicts():
    requirement = EvidenceRequirement("r1", EvidenceType.NUMERIC)
    items = [
        direct("ev-1", 10, valid_from="2024-01-01", valid_to="2024-12-31"),
        direct("ev-2", 12, valid_from="2025-01-01", valid_to="2025-12-31"),
    ]
    assert detect_evidence_conflicts([requirement], items) == []


def test_quality_profile_exposes_raw_dimensions_without_score():
    profiles = quality_profiles_from_bundle({"dwh": {"sql_results": [{
        "name": "observations", "result": {"rows": [
            {"entity_id": "station-1", "observation_date": "2025-04-01", "value_numeric": 1, "unit": "m3/s", "source_name": "source"},
            {"entity_id": "station-1", "observation_date": "2025-05-28", "value_numeric": 2, "unit": None},
        ]},
    }]}})
    assert profiles[0].row_count == 2
    assert profiles[0].entity_count == 1
    assert profiles[0].distinct_months == ("2025-04", "2025-05")
    assert profiles[0].known_unit_ratio == 0.5
    assert "quality_score" not in profiles[0].__dict__


def test_pipeline_parses_claim_trace_without_extra_llm_and_keeps_partial():
    class Runtime:
        model = "local-test"
        provider = "test"
        def invoke(self, **kwargs):
            raise AssertionError("No external LLM call allowed")

    pipeline = DecisionPipeline(runtime=Runtime())
    pipeline.decision_planner.plan = lambda question: ({
        "entities": ["Шарын"], "metrics": ["water_discharge"],
        "need_dwh": True, "need_graph": False,
    }, {})
    pipeline.retriever.retrieve = lambda **kwargs: ({
        "dwh": {"sql_results": [{"name": "observations", "result": {"rows": [
            {"entity_id": "station-1", "observation_date": "2025-04-01", "value_numeric": 24.9, "unit": "m3/s"},
            {"entity_id": "station-1", "observation_date": "2025-05-28", "value_numeric": 55.6, "unit": "m3/s"},
        ], "row_count": 2}}]},
        "graph": {}, "retrieval_metrics": {"execution_trace": [
            {"store": "dwh", "latency_ms": 2, "records_retrieved": 2, "status": "COMPLETED"},
        ]},
    }, {})
    pipeline.validator.validate = lambda **kwargs: {"status": "ok", "warnings": []}

    class Synthesizer:
        def synthesize(self, **kwargs):
            computed = kwargs["evidence"]["adaptive_evidence"]["computations"][0]
            return (
                '# Вывод\n\nНаблюдения доступны за апрель–май.\n\n'
                'Максимум среди доступных наблюдений 55.6 m3/s.\n\n'
                '```claim_trace_json\n'
                '{"claims":['
                '{"text":"Наблюдения доступны за апрель–май.","epistemic_type":"DIRECT","evidence_ids":["ev-1"]},'
                '{"text":"Максимум среди доступных наблюдений 55.6 m3/s.","epistemic_type":"COMPUTED","evidence_ids":["ev-1"],'
                f'"computation_id":"{computed["computation_id"]}"}}]}}'
                '\n```',
                {},
            )
    pipeline.synthesizer = Synthesizer()
    result = pipeline.run("Каков максимальный расход на Шарыне за 2025 год?")
    adaptive = result["evidence"]["adaptive_evidence"]
    assert result["decision_state"] == "PARTIAL"
    assert len(adaptive["computations"]) == 1
    assert len(adaptive["claim_evidence_links"]) == 2
    assert adaptive["claim_evidence_links"][1]["computation_id"] == adaptive["computations"][0]["computation_id"]
    assert "claim_trace_json" not in result["report"]
