import json

from research.semantic_evidence_projection_v026 import project_hpp_evidence


def _source(payload):
    return [{
        "id": "evidence-1",
        "content": json.dumps(payload, ensure_ascii=False),
        "stores": ["graph", "dwh"],
        "canonical_entity_ids": ["unprojected"],
    }]


def test_station_projection_selects_only_requested_source_record():
    task = {
        "group": {
            "task_family": "linked_station_temporal_coverage",
            "station": "station:target",
        },
        "required_stores": ["graph", "dwh"],
    }
    evidence = _source({
        "hpp_name": "Kapshagay HPP",
        "capacity_mw": 364,
        "relevant_stations": [
            {"station_entity_id": "station:other", "station_name": "Other", "observation_count_2024_plus": 1},
            {
                "station_entity_id": "station:target",
                "station_name": "Target",
                "post_code": "123",
                "river_name": "Ili",
                "role": "DOWNSTREAM",
                "role_evidence": "source-backed",
                "observation_count_2024_plus": 456,
                "parameters": ["discharge"],
                "period_start": "2024-01-01",
                "period_end": "2026-09-26",
            },
        ],
    })

    projected = project_hpp_evidence(task, evidence)
    payload = json.loads(projected[0]["content"])

    assert payload["station"]["station_name"] == "Target"
    assert payload["station"]["observation_count_2024_plus"] == 456
    assert "Other" not in projected[0]["content"]
    assert projected[0]["canonical_entity_ids"] == ["station:target"]
    assert projected[0]["projection"] == "TASK_SPECIFIC_SOURCE_BACKED_V026"


def test_generation_projection_preserves_only_source_backed_2024_plus_fields():
    task = {"group": {"task_family": "generation_resolution"}}
    evidence = _source({
        "hpp_name": "HPP",
        "capacity_mw": 100,
        "generation_2024_plus": {
            "fact_count": 12,
            "period_start_year": 2024,
            "period_end_year": 2026,
            "resolutions": ["ANNUAL"],
            "units": ["million_kWh"],
            "sources": ["KEGOC"],
            "ignored_internal_field": "not projected",
        },
    })

    payload = json.loads(project_hpp_evidence(task, evidence)[0]["content"])

    assert payload["generation_2024_plus"]["period_start_year"] == 2024
    assert payload["generation_2024_plus"]["sources"] == ["KEGOC"]
    assert "ignored_internal_field" not in payload["generation_2024_plus"]


def test_projection_never_reads_expected_answer_and_leaves_other_families_unchanged():
    evidence = _source({"hpp_name": "HPP"})
    task = {
        "group": {"task_family": "unrelated"},
        "expected": {"answer": "must not influence projection"},
    }

    assert project_hpp_evidence(task, evidence) is evidence
