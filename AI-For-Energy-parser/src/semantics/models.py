from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SemanticComponent:
    raw_text: str
    canonical_name: str
    entity_type: str
    confidence: float
    role: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )


@dataclass(frozen=True)
class SemanticDecomposition:
    matched: bool
    source_text: str

    water_body: SemanticComponent | None = None
    place: SemanticComponent | None = None

    unresolved_location_descriptor: str | None = None

    extraction_method: str = "none"
    warnings: tuple[str, ...] = ()
