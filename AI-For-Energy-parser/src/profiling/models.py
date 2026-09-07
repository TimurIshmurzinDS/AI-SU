from typing import Any
from pydantic import BaseModel, Field


class ColumnProfile(BaseModel):
    name: str
    row_count: int
    null_count: int
    null_ratio: float
    unique_count: int
    unique_ratio: float
    inferred_type: str
    type_confidence: float
    samples: list[Any] = Field(default_factory=list)
    min_value: Any | None = None
    max_value: Any | None = None


class TableProfile(BaseModel):
    table_id: str
    name: str | None = None
    row_count: int
    column_count: int
    columns: list[ColumnProfile] = Field(default_factory=list)


class StructuralProfile(BaseModel):
    asset_id: str
    parser_name: str | None = None
    table_profiles: list[TableProfile] = Field(default_factory=list)
    text_block_count: int = 0
    record_group_count: int = 0
    spatial_feature_count: int = 0
    image_count: int = 0
    linked_asset_count: int = 0
    schema_fingerprint: str | None = None
