from __future__ import annotations

from typing import Any

from pydantic import (
    BaseModel,
    Field,
)


class ResolvedEntity(BaseModel):
    mention: str

    matched: bool

    existing_uri: str | None = None

    existing_label: str | None = None

    existing_type: str | None = None

    confidence: float = 0.0

    method: str | None = None


class ProposedEntity(BaseModel):
    temp_id: str

    entity_type: str

    class_uri: str | None = None

    label: str | None = None

    existing_uri: str | None = None

    proposed_uri: str | None = None

    create_new: bool = False


class ProposedFact(BaseModel):
    subject: str

    predicate: str

    predicate_uri: str | None = None

    value: Any

    unit: str | None = None

    datatype_uri: str | None = None

    confidence: float | None = None


class ProposedRelation(BaseModel):
    subject: str

    predicate: str

    predicate_uri: str | None = None

    object: str

    confidence: float | None = None


class GraphChangeProposal(BaseModel):
    source_type: str

    event_type: str

    entities: list[
        ProposedEntity
    ] = Field(
        default_factory=list
    )

    resolved_entities: list[
        ResolvedEntity
    ] = Field(
        default_factory=list
    )

    facts: list[
        ProposedFact
    ] = Field(
        default_factory=list
    )

    relations: list[
        ProposedRelation
    ] = Field(
        default_factory=list
    )

    warnings: list[
        str
    ] = Field(
        default_factory=list
    )

    requires_review: bool = True

    safe_to_commit: bool = False
