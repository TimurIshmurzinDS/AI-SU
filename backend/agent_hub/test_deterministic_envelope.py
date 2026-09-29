from __future__ import annotations

import json

from backend.agent_hub.deterministic_envelope import (
    assemble_external_response,
    build_anthropic_synthesis_view,
    build_aliases,
    contains_opaque_identifier,
    replace_known_ids,
    serialize_internal_response,
)


def semantic(*, decision="SATISFIED", refs=None, answer="Подтверждено."):
    return {
        "decision": decision,
        "answer": answer,
        "evidence_refs": list(refs or []),
        "unsupported_claims": [],
    }


def test_case_1_selected_alias_builds_all_deterministic_fields() -> None:
    aliases = build_aliases([
        {
            "evidence_id": "ev_11111111111111111111111111111111",
            "store": "dwh",
            "canonical_entity_ids": ["ent_11111111111111111111111111111111"],
            "content": "fact",
        }
    ])
    result = assemble_external_response(
        semantic(refs=["E1"]), aliases,
        resolver_entity_ids=["ent_22222222222222222222222222222222"],
    )
    assert result.response["citations"] == ["ev_11111111111111111111111111111111"]
    assert result.response["tools"] == ["dwh"]
    assert result.response["resolved_entity_ids"] == [
        "ent_22222222222222222222222222222222",
        "ent_11111111111111111111111111111111",
    ]


def test_case_2_tools_are_deduplicated() -> None:
    aliases = build_aliases([
        {"evidence_id": "ev_11111111111111111111111111111111", "store": "dwh"},
        {"evidence_id": "ev_22222222222222222222222222222222", "store": "dwh"},
    ])
    assert assemble_external_response(semantic(refs=["E1", "E2"]), aliases).response["tools"] == ["dwh"]


def test_case_3_entity_ids_are_deduplicated() -> None:
    entity = "ent_11111111111111111111111111111111"
    aliases = build_aliases([
        {"evidence_id": "ev_11111111111111111111111111111111", "canonical_entity_ids": [entity]},
        {"evidence_id": "ev_22222222222222222222222222222222", "canonical_entity_ids": [entity]},
    ])
    result = assemble_external_response(semantic(refs=["E1", "E2"]), aliases, resolver_entity_ids=[entity])
    assert result.response["resolved_entity_ids"] == [entity]


def test_case_4_unknown_alias_is_dropped_and_recorded() -> None:
    aliases = build_aliases([{"evidence_id": "ev_11111111111111111111111111111111"}])
    result = assemble_external_response(semantic(refs=["E1", "E999", "E1"]), aliases)
    assert result.response["citations"] == ["ev_11111111111111111111111111111111"]
    assert result.violations == (
        "UNKNOWN_EVIDENCE_ALIAS:E999",
        "DUPLICATE_EVIDENCE_ALIAS:E1",
    )


def test_case_5_insufficient_without_refs_has_no_fabricated_metadata() -> None:
    aliases = build_aliases([{"evidence_id": "ev_11111111111111111111111111111111", "store": "dwh"}])
    result = assemble_external_response(semantic(decision="INSUFFICIENT", refs=[], answer="Недостаточно данных."), aliases)
    assert result.response["citations"] == []
    assert result.response["tools"] == []
    assert result.response["resolved_entity_ids"] == []


def test_case_6_entity_name_in_answer_does_not_fabricate_id() -> None:
    result = assemble_external_response(
        semantic(refs=[], answer="Кербулакская ГЭС упомянута в вопросе."), ()
    )
    assert result.response["resolved_entity_ids"] == []


def test_case_7_model_visible_contract_and_prompt_have_no_opaque_ids() -> None:
    evidence_id = "ev_11111111111111111111111111111111"
    entity_id = "ent_22222222222222222222222222222222"
    aliases = build_aliases([{"evidence_id": evidence_id, "store": "dwh"}])
    safe_prompt = replace_known_ids(
        f"[{evidence_id}] entity={entity_id}", aliases, {entity_id: "ENTITY_1"}
    )
    target = serialize_internal_response(semantic(refs=["E1"]))
    assert not contains_opaque_identifier(safe_prompt)
    assert not contains_opaque_identifier(target)
    assert tuple(json.loads(target)) == (
        "decision", "answer", "evidence_refs", "unsupported_claims"
    )


def test_production_synthesis_view_is_bounded_and_alias_only() -> None:
    entity = "ent_22222222222222222222222222222222"
    evidence = {
        "adaptive_evidence": {
            "evidence_items": [{
                "evidence_id": "ev_11111111111111111111111111111111",
                "store": "dwh",
                "evidence_type": "NUMERIC",
                "epistemic_type": "DIRECT",
                "canonical_entity_id": entity,
                "value": {"row_count": 100, "rows": [
                    {"entity_id": entity, "value": index} for index in range(100)
                ]},
            }],
            "coverage": {"evidence_ids": ["ev_11111111111111111111111111111111"]},
            "computations": [],
        }
    }
    view, aliases, _ = build_anthropic_synthesis_view(evidence)
    serialized = json.dumps(view, ensure_ascii=False)
    assert aliases[0].alias == "E1"
    assert "E1" in serialized
    assert "ENTITY_1" in serialized
    assert not contains_opaque_identifier(serialized)
    assert view["evidence_items"][0]["value"]["rows"][-1] == {"truncated_items": 70}
