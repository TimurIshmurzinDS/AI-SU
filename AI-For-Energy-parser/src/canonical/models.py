from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field


CanonicalEntityStatus = Literal["ACTIVE", "REVIEW"]


class EntitySourceRef(BaseModel):
    asset_id: str
    source_name: str | None = None
    raw_name: str
    evidence_ids: list[str] = Field(default_factory=list)


class CanonicalEntity(BaseModel):
    entity_id: str
    entity_type: str
    canonical_name: str
    normalized_name: str
    region: str | None = None
    aliases: list[str] = Field(default_factory=list)
    source_refs: list[EntitySourceRef] = Field(default_factory=list)
    status: CanonicalEntityStatus = "ACTIVE"
    metadata: dict[str, Any] = Field(default_factory=dict)


class CanonicalFactSource(BaseModel):
    asset_id: str
    source_name: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    validation_score: float


class CanonicalFact(BaseModel):
    canonical_fact_id: str
    fact_key: str
    entity_id: str
    entity_type: str
    domain: str
    parameter: str
    value: Any
    unit: str | None = None
    observation_date: date | None = None
    region: str | None = None
    sources: list[CanonicalFactSource] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
