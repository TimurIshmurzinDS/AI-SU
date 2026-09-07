from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


Aggregation = Literal["none", "sum", "avg", "min", "max", "count", "count_distinct"]
FilterOperator = Literal[
    "eq", "neq", "gt", "gte", "lt", "lte",
    "contains", "starts_with", "in", "not_in",
    "between", "is_null", "not_null",
]


class MeasureSpec(BaseModel):
    field: str
    aggregation: Aggregation = "sum"
    alias: str | None = None


class FilterSpec(BaseModel):
    field: str
    operator: FilterOperator = "eq"
    value: Any = None


class OrderSpec(BaseModel):
    field: str
    direction: Literal["asc", "desc"] = "asc"


class AnalyticsQuery(BaseModel):
    dataset: str
    dimensions: list[str] = Field(default_factory=list)
    measures: list[MeasureSpec] = Field(default_factory=list)
    filters: list[FilterSpec] = Field(default_factory=list)
    order_by: list[OrderSpec] = Field(default_factory=list)
    limit: int = Field(default=500, ge=1, le=5000)
