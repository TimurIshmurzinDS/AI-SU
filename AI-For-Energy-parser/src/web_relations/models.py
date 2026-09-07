from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


RelationStatus = Literal[
    "VALIDATED",
    "REVIEW",
    "REJECTED",
]


class RelationEvidence(BaseModel):
    source_name: str
    source_url: str
    evidence_text: str
    canonical_fact_ids: list[str] = Field(
        default_factory=list
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class RelationCandidate(BaseModel):
    relation_candidate_id: str

    subject_entity_id: str
    subject_name: str
    subject_type: str

    predicate: str

    object_entity_id: str
    object_name: str
    object_type: str

    evidence: RelationEvidence

    confidence: float = 0.0
    status: RelationStatus = "REVIEW"
    validation_reasons: list[str] = Field(
        default_factory=list
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict
    )
