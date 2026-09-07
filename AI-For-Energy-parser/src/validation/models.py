from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from src.facts.models import CandidateFact


ValidationDecision = Literal[
    "VALIDATED",
    "REVIEW",
    "REJECTED",
]

ValidationSeverity = Literal[
    "info",
    "warning",
    "error",
]


class ValidationIssue(BaseModel):
    code: str
    severity: ValidationSeverity
    message: str
    field: str | None = None
    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class ValidatedFact(BaseModel):
    candidate: CandidateFact
    decision: ValidationDecision
    validation_score: float = Field(
        ge=0.0,
        le=1.0,
    )

    normalized_value: Any = None
    normalized_unit: str | None = None

    issues: list[ValidationIssue] = Field(
        default_factory=list
    )

    checks: dict[str, Any] = Field(
        default_factory=dict
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )
