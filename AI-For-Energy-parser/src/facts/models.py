from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.core.models import new_id
from src.extraction.models import SourceLocator


FactStatus = Literal[
    "candidate",
    "validated",
    "rejected",
]


class FactEvidenceRef(BaseModel):
    evidence_id: str
    kind: str
    locator: SourceLocator | None = None


class CandidateFact(BaseModel):
    fact_id: str = Field(
        default_factory=lambda: new_id("fact")
    )

    asset_id: str

    domain: str = "generic"

    entity_type: str | None = None
    entity_raw: str | None = None
    entity_key: str | None = None

    parameter: str

    value: float | int | str | bool | None = None
    value_text: str | None = None
    unit: str | None = None

    observation_date: date | None = None
    region: str | None = None

    confidence: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
    )

    status: FactStatus = "candidate"

    extraction_method: str

    evidence: list[FactEvidenceRef] = Field(
        default_factory=list
    )

    quality_flags: list[str] = Field(
        default_factory=list
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )
