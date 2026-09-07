from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class WebSemanticEntity(BaseModel):
    entity_type: str
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    region: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    source_text: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class WebSemanticFact(BaseModel):
    subject_type: str
    subject_name: str

    parameter: str

    value: float | int | None = None
    value_text: str | None = None
    unit: str | None = None

    observed_date: date | None = None
    period_year: int | None = None

    comparator: str | None = None

    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    source_text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class WebSemanticRelation(BaseModel):
    subject_type: str
    subject_name: str

    predicate: str

    object_type: str
    object_name: str

    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    source_text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class WebSemanticPreview(BaseModel):
    source_name: str
    source_url: str

    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    title: str | None = None

    entities: list[WebSemanticEntity] = Field(default_factory=list)
    facts: list[WebSemanticFact] = Field(default_factory=list)
    relations: list[WebSemanticRelation] = Field(default_factory=list)

    warnings: list[str] = Field(default_factory=list)
