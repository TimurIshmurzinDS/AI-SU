from typing import Any, Literal

from pydantic import BaseModel, Field

from src.core.models import new_id
from src.extraction.models import SourceLocator


EvidenceKind = Literal[
    "metadata",
    "text_block",
    "ocr_text_block",
    "reconstructed_text_block",
    "table_row",
    "record",
    "spatial_feature",
    "linked_asset",
    "image",
]


class EvidenceUnit(BaseModel):
    evidence_id: str = Field(
        default_factory=lambda: new_id("ev")
    )

    asset_id: str
    kind: EvidenceKind

    # Raw extracted content. Still source-oriented, not domain-normalized.
    content: Any

    # Search/model-friendly representation.
    text: str | None = None

    locator: SourceLocator | None = None

    parser_name: str | None = None
    source_format: str | None = None

    extraction_confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )

    warnings: list[str] = Field(
        default_factory=list
    )


class EvidenceManifest(BaseModel):
    asset_id: str
    total_units: int

    counts: dict[str, int] = Field(
        default_factory=dict
    )

    evidence_path: str
