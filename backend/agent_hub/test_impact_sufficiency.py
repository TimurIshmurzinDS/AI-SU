from backend.agent_hub.adaptive_evidence import (
    DecisionState,
    EvidenceRequirement,
    EvidenceRequirementAnalyzer,
    EvidenceSufficiencyController,
    EvidenceType,
    RequirementStatus,
    evidence_items_from_bundle,
)
from backend.agent_hub.decision_pipeline import _normalize_hpp_hydrology_purposes


def _requirements():
    return [
        EvidenceRequirement("r1", EvidenceType.NUMERIC),
        EvidenceRequirement("r2", EvidenceType.HYDROLOGICAL_IMPACT),
        EvidenceRequirement("r3", EvidenceType.PROVENANCE),
    ]


def _coverage(bundle):
    requirements = _requirements()
    items = evidence_items_from_bundle(requirements, bundle)
    return items, EvidenceSufficiencyController().evaluate(requirements, items)


def test_exact_impact_query_requires_hydrological_impact_evidence():
    analysis = EvidenceRequirementAnalyzer().analyze(
        "Каков импакт ГЭС на расход воды?",
        {
            "metrics": ["water discharge"],
            "analysis_tasks": ["impact_assessment", "downstream_effect"],
            "need_dwh": True,
            "need_graph": True,
        },
    )
    assert EvidenceType.HYDROLOGICAL_IMPACT in {item.type for item in analysis["requirements"]}


def test_discharge_rows_and_topology_are_not_impact_evidence():
    rows = [
        {
            "hpp_entity_id": "hpp-1",
            "station_entity_id": "station-1",
            "station_role": "RELATED_SAME_RIVER",
            "observation_date": f"2025-01-{(index % 28) + 1:02d}",
            "parameter_name": "water discharge",
            "value_numeric": float(index),
        }
        for index in range(250)
    ]
    bundle = {
        "dwh": {"sql_results": [
            {"name": "daily", "result": {"row_count": 250, "rows": rows}},
            {"name": "topology", "result": {"row_count": 1, "rows": [
                {"facility_entity_id": "hpp-1", "station_entity_id": "station-1", "station_role": "RELATED_SAME_RIVER"}
            ]}},
        ]},
        "graph": {},
    }
    items, coverage = _coverage(bundle)
    impact = next(item for item in coverage.requirements if item.evidence_type == EvidenceType.HYDROLOGICAL_IMPACT)
    daily = next(item for item in items if item.source_id == "daily")
    assert daily.evidence_type == EvidenceType.NUMERIC
    assert EvidenceType.ENTITY not in daily.supported_evidence_types
    assert impact.status == RequirementStatus.MISSING
    assert coverage.decision == DecisionState.PARTIAL


def test_null_association_is_diagnostic_not_successful_impact_analysis():
    bundle = {"dwh": {"sql_results": [{
        "name": "association",
        "result": {"row_count": 1, "rows": [{
            "hpp_entity_id": "hpp-1",
            "paired_quarter_count": 0,
            "pearson_correlation": None,
        }]},
    }]}, "graph": {}}
    items, coverage = _coverage(bundle)
    association = next(item for item in items if item.source_id == "association")
    impact = next(item for item in coverage.requirements if item.evidence_type == EvidenceType.HYDROLOGICAL_IMPACT)
    assert association.evidence_type == EvidenceType.STATISTICAL
    assert association.metadata["statistical_association_available"] is False
    assert EvidenceType.ENTITY not in association.supported_evidence_types
    assert impact.status == RequirementStatus.MISSING
    assert coverage.decision == DecisionState.PARTIAL


def test_valid_paired_generation_and_discharge_can_satisfy_impact_requirement():
    rows = [
        {
            "hpp_entity_id": "hpp-1",
            "quarter": quarter,
            "generation_value": float(quarter * 10),
            "validated_hydrology_value_mean": float(quarter * 3),
            "meets_coverage_threshold": True,
        }
        for quarter in (1, 2, 3, 4)
    ]
    bundle = {"dwh": {"sql_results": [{
        "name": "paired_quarterly", "result": {"row_count": 4, "rows": rows}
    }]}, "graph": {}}
    items, coverage = _coverage(bundle)
    impact_item = next(item for item in items if item.evidence_type == EvidenceType.HYDROLOGICAL_IMPACT)
    impact = next(item for item in coverage.requirements if item.evidence_type == EvidenceType.HYDROLOGICAL_IMPACT)
    assert impact_item.value["analytical_basis"] == "TEMPORALLY_MATCHED_OPERATION_AND_DISCHARGE"
    assert impact_item.metadata["causal_inference_allowed"] is False
    assert impact.status == RequirementStatus.SATISFIED
    assert coverage.decision == DecisionState.ANSWER


def test_proven_upstream_downstream_pair_allows_diagnostic_but_not_causal_label():
    rows = [
        {
            "hpp_entity_id": "hpp-1",
            "station_entity_id": f"station-{role.lower()}",
            "station_role": role,
            "observation_date": "2025-01-10",
            "parameter_name": "water discharge",
            "value_numeric": value,
        }
        for role, value in (("UPSTREAM", 12.0), ("DOWNSTREAM", 10.0))
    ]
    bundle = {"dwh": {"sql_results": [{
        "name": "upstream_downstream", "result": {"row_count": 2, "rows": rows}
    }]}, "graph": {}}
    items, coverage = _coverage(bundle)
    impact_item = next(item for item in items if item.evidence_type == EvidenceType.HYDROLOGICAL_IMPACT)
    assert impact_item.value["analytical_basis"] == "TEMPORALLY_COMPARABLE_UPSTREAM_DOWNSTREAM_DISCHARGE"
    assert impact_item.value["causal_impact_established"] is False
    assert impact_item.metadata["causal_inference_allowed"] is False
    assert coverage.decision == DecisionState.ANSWER


def test_hpp_hydrology_query_purposes_do_not_overclaim_impact_or_causality():
    plan = {"sql_queries": [
        {"sql": "SELECT * FROM vw_hpp_hydrology_daily", "purpose": "direct operational impact"},
        {"sql": "SELECT * FROM vw_hpp_hydrology_quarterly_association", "purpose": "impact causality"},
    ]}
    _normalize_hpp_hydrology_purposes(plan)
    assert "when combined with sufficient operational evidence" in plan["sql_queries"][0]["purpose"]
    assert "does not establish causality" in plan["sql_queries"][1]["purpose"]
