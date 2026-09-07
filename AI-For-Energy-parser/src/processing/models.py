from typing import Any, Literal
from pydantic import BaseModel, Field


FilterOperator = Literal[
    "equals",
    "not_equals",
    "contains",
    "not_contains",
    "in",
    "not_in",
    "is_null",
    "not_null",
    "gt",
    "gte",
    "lt",
    "lte",
]


class FilterRule(BaseModel):
    column: str
    operator: FilterOperator
    value: Any = None
    case_sensitive: bool = False


class ValueMapRule(BaseModel):
    column: str
    output_column: str
    mapping: dict[str, str]
    case_sensitive: bool = False
    keep_unmapped: bool = True


class FreshnessRule(BaseModel):
    column: str
    cutoff_date: str
    output_column: str = "__freshness_status"
    current_label: str = "current"
    stale_label: str = "stale"
    unknown_label: str = "unknown"


class CoordinateRule(BaseModel):
    latitude_column: str
    longitude_column: str
    output_column: str = "__coordinates_valid"

    min_latitude: float = -90.0
    max_latitude: float = 90.0
    min_longitude: float = -180.0
    max_longitude: float = 180.0

    # Optional coarse project bounds. Useful for flagging obviously wrong coordinates
    # without using them yet as a hard geographic filter.
    project_min_latitude: float | None = None
    project_max_latitude: float | None = None
    project_min_longitude: float | None = None
    project_max_longitude: float | None = None
    project_flag_column: str = "__coordinates_in_project_bbox"


class ProcessingConfig(BaseModel):
    sheet: str | None = None
    header_row: int | None = None

    filters: list[FilterRule] = Field(default_factory=list)

    select_columns: list[str] = Field(default_factory=list)
    drop_columns: list[str] = Field(default_factory=list)

    drop_empty_rows: bool = True
    drop_empty_columns: bool = True

    normalize_strings: bool = True
    normalize_numbers: bool = True
    normalize_dates: bool = False

    add_provenance: bool = True

    value_maps: list[ValueMapRule] = Field(default_factory=list)
    freshness_rules: list[FreshnessRule] = Field(default_factory=list)
    coordinate_rules: list[CoordinateRule] = Field(default_factory=list)

    output_name: str | None = None
