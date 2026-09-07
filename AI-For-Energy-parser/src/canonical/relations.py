from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


RelationStatus = Literal[
    "ACTIVE",
    "REVIEW",
]


class CanonicalRelation(BaseModel):
    relation_id: str

    subject_entity_id: str
    predicate: str
    object_entity_id: str

    status: RelationStatus = "ACTIVE"

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class CanonicalAssertion(BaseModel):
    assertion_id: str
    relation_id: str

    asset_id: str
    source_name: str | None = None

    evidence_ids: list[str] = Field(
        default_factory=list
    )

    confidence: float = 1.0
    extraction_method: str

    source_text: str | None = None

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )
