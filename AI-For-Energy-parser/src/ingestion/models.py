from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from src.core.enums import (
    AssetFormat,
    IngestionStatus,
    SourceOrigin,
)
from src.core.models import new_id, utc_now


class DetectedFormat(BaseModel):
    format: AssetFormat = AssetFormat.UNKNOWN
    mime_type: str | None = None

    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
    )

    evidence: list[str] = Field(default_factory=list)


class SourceAsset(BaseModel):
    asset_id: str = Field(
        default_factory=lambda: new_id("asset")
    )

    ingestion_id: str = Field(
        default_factory=lambda: new_id("ing")
    )

    source_origin: SourceOrigin

    original_filename: str

    input_path: str | None = None
    stored_path: str | None = None

    source_url: str | None = None
    source_name: str | None = None

    detected_format: AssetFormat = AssetFormat.UNKNOWN
    detected_mime: str | None = None
    format_confidence: float = 0.0

    sha256: str | None = None
    size_bytes: int | None = None

    publication_date: date | None = None
    retrieved_at: datetime = Field(default_factory=utc_now)

    region_hint: str | None = None

    status: IngestionStatus = IngestionStatus.RECEIVED

    metadata: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)