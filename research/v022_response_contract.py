"""Canonical v0.2.2 SFT response serialization matching the frozen evaluator."""
from __future__ import annotations

import json
from typing import Any


KEYS = (
    "decision", "answer", "citations", "tools", "resolved_entity_ids", "unsupported_claims"
)
DECISIONS = {"SATISFIED", "INSUFFICIENT", "CONFLICTING", "NOT_APPLICABLE"}


def canonical_response(*, decision: str, answer: str, citations: list[str], tools: list[str],
                       resolved_entity_ids: list[str], unsupported_claims: list[str]) -> dict[str, Any]:
    response = {
        "decision": decision,
        "answer": answer.strip(),
        "citations": list(dict.fromkeys(map(str, citations))),
        "tools": list(dict.fromkeys(map(str, tools))),
        "resolved_entity_ids": list(dict.fromkeys(map(str, resolved_entity_ids))),
        "unsupported_claims": list(dict.fromkeys(map(str, unsupported_claims))),
    }
    validate_response(response)
    return response


def validate_response(value: Any) -> None:
    if not isinstance(value, dict) or tuple(value) != KEYS:
        raise ValueError("RESPONSE_KEYS_MISMATCH")
    if value["decision"] not in DECISIONS:
        raise ValueError("INVALID_DECISION")
    if not isinstance(value["answer"], str) or len(value["answer"].split()) > 35:
        raise ValueError("INVALID_ANSWER")
    for key in KEYS[2:]:
        if not isinstance(value[key], list) or not all(isinstance(item, str) for item in value[key]):
            raise ValueError(f"INVALID_{key.upper()}")
        if len(value[key]) != len(set(value[key])):
            raise ValueError(f"DUPLICATE_{key.upper()}")


def serialize_response(value: dict[str, Any]) -> str:
    validate_response(value)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def parse_response(raw: str) -> dict[str, Any]:
    value = json.loads(raw)
    validate_response(value)
    return value
