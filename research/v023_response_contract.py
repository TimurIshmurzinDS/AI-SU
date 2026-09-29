"""QLoRA v0.2.3 semantic-only internal response contract."""

from __future__ import annotations

from typing import Any

from backend.agent_hub.deterministic_envelope import (
    INTERNAL_KEYS,
    parse_internal_response,
    serialize_internal_response,
    validate_internal_response,
)


KEYS = INTERNAL_KEYS


def canonical_internal_response(
    *,
    decision: str,
    answer: str,
    evidence_refs: list[str],
    unsupported_claims: list[str],
) -> dict[str, Any]:
    value = {
        "decision": decision,
        "answer": answer.strip(),
        "evidence_refs": list(evidence_refs),
        "unsupported_claims": list(unsupported_claims),
    }
    validate_internal_response(value)
    return value


__all__ = [
    "KEYS",
    "canonical_internal_response",
    "parse_internal_response",
    "serialize_internal_response",
    "validate_internal_response",
]

