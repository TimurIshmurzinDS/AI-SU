from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import (
    BaseModel,
    Field,
)


# ============================================================
# General semantic kinds
# ============================================================

class SemanticRole(
    str,
    Enum,
):
    ENTITY = "entity"
    IDENTIFIER = "identifier"
    ATTRIBUTE = "attribute"
    MEASUREMENT = "measurement"
    RELATION = "relation"
    TIME = "time"
    UNIT = "unit"
    GEOMETRY = "geometry"
    TEXT = "text"
    IGNORE = "ignore"
    UNKNOWN = "unknown"


class KnowledgeKind(
    str,
    Enum,
):
    STATIC_FACT = "static_fact"
    OBSERVATION = "observation"
    TEMPORAL_STATE = "temporal_state"
    EVENT = "event"
    FORECAST = "forecast"
    RELATION = "relation"
    UNKNOWN = "unknown"


# ============================================================
# Source description
# ============================================================

class SourceSemanticContext(BaseModel):
    filename: str | None = None
    sheet_name: str | None = None

    source_language: str | None = None

    domain: str | None = None
    topic: str | None = None

    description: str | None = None


# ============================================================
# Column interpretation
# ============================================================

class ColumnSemanticProfile(BaseModel):
    column: str

    role: SemanticRole

    concept: str | None = None

    entity_type: str | None = None

    target_entity_type: str | None = None

    predicate: str | None = None

    knowledge_kind: KnowledgeKind = (
        KnowledgeKind.UNKNOWN
    )

    datatype: str | None = None
    unit: str | None = None

    time_column: str | None = None
    unit_column: str | None = None

    nullable: bool = True

    confidence: float = 0.0

    reasoning_summary: str | None = None


# ============================================================
# Entity definitions
# ============================================================

class EntitySemanticProfile(BaseModel):
    entity_type: str

    source_columns: list[str] = Field(
        default_factory=list
    )

    identifier_columns: list[str] = Field(
        default_factory=list
    )

    label_columns: list[str] = Field(
        default_factory=list
    )

    description: str | None = None

    confidence: float = 0.0


# ============================================================
# Relation definitions
# ============================================================

class RelationSemanticProfile(BaseModel):
    subject_entity_type: str

    predicate: str

    object_entity_type: str

    source_columns: list[str] = Field(
        default_factory=list
    )

    confidence: float = 0.0


# ============================================================
# Full table profile
# ============================================================

class TableSemanticProfile(BaseModel):
    source: SourceSemanticContext

    table_kind: str | None = None

    primary_entity_type: str | None = None

    entities: list[
        EntitySemanticProfile
    ] = Field(
        default_factory=list
    )

    columns: list[
        ColumnSemanticProfile
    ] = Field(
        default_factory=list
    )

    relations: list[
        RelationSemanticProfile
    ] = Field(
        default_factory=list
    )

    time_columns: list[str] = Field(
        default_factory=list
    )

    geometry_columns: list[str] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )

    ontology_extensions_required: list[
        str
    ] = Field(
        default_factory=list
    )

    confidence: float = 0.0


# ============================================================
# Input given to semantic profiler
# ============================================================

class TableSample(BaseModel):
    filename: str | None = None
    sheet_name: str | None = None

    columns: list[str]

    inferred_dtypes: dict[
        str,
        str,
    ] = Field(
        default_factory=dict
    )

    rows: list[
        dict[str, Any]
    ] = Field(
        default_factory=list
    )

    total_rows: int = 0
