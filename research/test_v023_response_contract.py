import json

import pytest

from research.v023_response_contract import (
    canonical_internal_response,
    parse_internal_response,
    serialize_internal_response,
)


def test_internal_contract_round_trip() -> None:
    value = canonical_internal_response(
        decision="SATISFIED",
        answer="Подтверждено.",
        evidence_refs=["E1", "E2"],
        unsupported_claims=[],
    )
    assert parse_internal_response(serialize_internal_response(value)) == value


def test_internal_contract_rejects_old_deterministic_fields() -> None:
    value = {
        "decision": "SATISFIED",
        "answer": "ok",
        "citations": ["ev_opaque"],
        "tools": ["dwh"],
        "resolved_entity_ids": ["ent_opaque"],
        "unsupported_claims": [],
    }
    with pytest.raises(ValueError, match="INTERNAL_RESPONSE_KEYS_MISMATCH"):
        parse_internal_response(json.dumps(value))
