from typing import Any
from pydantic import BaseModel, Field
from src.core.models import new_id


class SourceLocator(BaseModel):
    asset_id: str
    page: int | None = None
    sheet: str | None = None
    row: int | None = None
    column: str | None = None
    table_id: str | None = None
    json_path: str | None = None
    xpath: str | None = None
    css_selector: str | None = None
    bbox: list[float] | None = None


class ExtractionWarning(BaseModel):
    code: str
    message: str
    severity: str = "warning"
    locator: SourceLocator | None = None


class ExtractedValue(BaseModel):
    raw_value: Any = None
    inferred_type: str | None = None
    extraction_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    locator: SourceLocator | None = None
    warnings: list[ExtractionWarning] = Field(default_factory=list)


class ExtractedTable(BaseModel):
    table_id: str = Field(default_factory=lambda: new_id("table"))
    name: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[ExtractedValue]] = Field(default_factory=list)
    locator: SourceLocator | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TextBlock(BaseModel):
    block_id: str = Field(default_factory=lambda: new_id("text"))
    text: str
    locator: SourceLocator
    extraction_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RecordGroup(BaseModel):
    group_id: str = Field(default_factory=lambda: new_id("records"))
    name: str | None = None
    records: list[dict[str, ExtractedValue]] = Field(default_factory=list)
    locator: SourceLocator | None = None


class SpatialFeature(BaseModel):
    feature_id: str = Field(default_factory=lambda: new_id("feature"))
    geometry: dict[str, Any]
    properties: dict[str, ExtractedValue] = Field(default_factory=dict)
    original_crs: str | None = None
    locator: SourceLocator


class LinkedAsset(BaseModel):
    url: str
    suspected_format: str | None = None
    label: str | None = None
    locator: SourceLocator | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExtractedImage(BaseModel):
    image_id: str = Field(default_factory=lambda: new_id("image"))
    stored_path: str | None = None
    locator: SourceLocator
    width: int | None = None
    height: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExtractedDocument(BaseModel):
    document_id: str = Field(default_factory=lambda: new_id("doc"))
    asset_id: str
    parser_name: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    text_blocks: list[TextBlock] = Field(default_factory=list)
    tables: list[ExtractedTable] = Field(default_factory=list)
    record_groups: list[RecordGroup] = Field(default_factory=list)
    spatial_features: list[SpatialFeature] = Field(default_factory=list)
    images: list[ExtractedImage] = Field(default_factory=list)
    linked_assets: list[LinkedAsset] = Field(default_factory=list)
    warnings: list[ExtractionWarning] = Field(default_factory=list)
