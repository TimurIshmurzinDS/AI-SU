from typing import Literal

from pydantic import BaseModel, Field


class Attribute(BaseModel):
    key: str
    value: str


class EntityCandidate(BaseModel):
    local_id: str
    entity_type: str
    canonical_name: str

    aliases: list[str] = Field(default_factory=list)
    attributes: list[Attribute] = Field(default_factory=list)

    evidence: str


class RelationCandidate(BaseModel):
    subject_local_id: str
    predicate: str
    object_local_id: str

    evidence: str

    confidence: float = Field(
        ge=0.0,
        le=1.0,
    )


class ObservationCandidate(BaseModel):
    entity_local_id: str

    metric: str
    value: str

    unit: str | None = None
    observed_at: str | None = None

    evidence: str


class FileAnalysis(BaseModel):
    file_name: str

    domain: Literal[
        "energy",
        "water",
        "energy_and_water",
        "administrative",
        "unknown",
    ]

    document_type: str
    summary: str

    entities: list[EntityCandidate] = Field(
        default_factory=list
    )

    relations: list[RelationCandidate] = Field(
        default_factory=list
    )

    observations: list[ObservationCandidate] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )