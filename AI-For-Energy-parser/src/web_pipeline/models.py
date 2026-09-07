from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class WebPipelineCandidate(BaseModel):
    candidate_id: str
    source_name: str
    source_url: str

    subject_type: str
    subject_name: str
    parameter: str

    value: float | int | None = None
    value_text: str | None = None
    unit: str | None = None

    observed_date: date | None = None
    period_year: int | None = None
    comparator: str | None = None

    confidence: float = Field(ge=0.0, le=1.0)

    evidence_text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class WebValidationResult(BaseModel):
    candidate_id: str
    decision: str
    reasons: list[str] = Field(default_factory=list)


class WebCanonicalFact(BaseModel):
    canonical_fact_id: str
    entity_key: str

    source_name: str
    source_url: str

    subject_type: str
    subject_name: str
    parameter: str

    value: float | int | None = None
    value_text: str | None = None
    unit: str | None = None

    observed_date: date | None = None
    period_year: int | None = None
    comparator: str | None = None

    confidence: float

    evidence_text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class WebPipelineRun(BaseModel):
    source_name: str

    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    candidates: list[WebPipelineCandidate] = Field(default_factory=list)
    validation: list[WebValidationResult] = Field(default_factory=list)
    canonical_facts: list[WebCanonicalFact] = Field(default_factory=list)
