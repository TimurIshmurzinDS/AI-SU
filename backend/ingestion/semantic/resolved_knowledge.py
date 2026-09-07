from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from backend.ingestion.semantic.schemas import (
    KnowledgeKind,
)


class ResolvedEntity(BaseModel):
    temp_id: str

    entity_type: str
    label: str | None = None

    uri: str

    class_uri: str | None = None

    existing: bool = False

    resolver_method: str | None = None
    resolver_score: float = 0.0

    external_id: str | None = None

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class ResolvedFact(BaseModel):
    subject_uri: str

    predicate: str
    predicate_uri: str | None = None

    value: Any

    datatype: str | None = None
    datatype_uri: str | None = None

    unit: str | None = None

    knowledge_kind: KnowledgeKind

    observed_at: Any | None = None

    source_column: str
    source_row: int

    confidence: float = 1.0

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class ResolvedRelation(BaseModel):
    subject_uri: str

    predicate: str
    predicate_uri: str | None = None

    object_uri: str

    source_column: str
    source_row: int

    confidence: float = 1.0

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class ResolvedKnowledgeBatch(BaseModel):
    source_filename: str | None = None
    sheet_name: str | None = None

    entities: list[
        ResolvedEntity
    ] = Field(
        default_factory=list
    )

    facts: list[
        ResolvedFact
    ] = Field(
        default_factory=list
    )

    relations: list[
        ResolvedRelation
    ] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )
