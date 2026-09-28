import json

from research.hf_baseline_eval import parse_json
from research.v022_response_contract import canonical_response, parse_response, serialize_response


def test_target_round_trip_and_evaluator_parser_compatibility() -> None:
    target = canonical_response(
        decision="SATISFIED", answer="Подтверждённый ответ.", citations=["ev-1"],
        tools=["dwh", "provenance"], resolved_entity_ids=["ent-1"], unsupported_claims=[],
    )
    raw = serialize_response(target)
    assert parse_response(raw) == target
    parsed_by_evaluator = parse_json(raw)
    assert {key: parsed_by_evaluator[key] for key in target} == target


def test_contract_rejects_free_text_and_extra_keys() -> None:
    for raw in ("обычный текст", json.dumps({
        "decision": "SATISFIED", "answer": "ok", "citations": [], "tools": [],
        "resolved_entity_ids": [], "unsupported_claims": [], "extra": True,
    })):
        try:
            parse_response(raw)
        except (ValueError, json.JSONDecodeError):
            pass
        else:
            raise AssertionError("invalid target accepted")


def test_contract_rejects_non_evaluator_decision() -> None:
    try:
        canonical_response(
            decision="ANSWER", answer="ok", citations=[], tools=[],
            resolved_entity_ids=[], unsupported_claims=[],
        )
    except ValueError as exc:
        assert str(exc) == "INVALID_DECISION"
    else:
        raise AssertionError("invalid decision accepted")
