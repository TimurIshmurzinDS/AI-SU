from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from .enums import (
    KnowledgeEventType,
    SourceType,
)


class SourceMetadata(BaseModel):
    source_type: SourceType

    filename: str | None = None
    mime_type: str | None = None

    source_id: str | None = None
    origin: str | None = None

    received_at: datetime = Field(
        default_factory=datetime.utcnow
    )


class TableData(BaseModel):
    name: str | None = None

    columns: list[str] = Field(
        default_factory=list
    )

    rows: list[
        dict[str, Any]
    ] = Field(
        default_factory=list
    )


class SensorMeasurement(BaseModel):
    timestamp: datetime

    metric: str

    value: float | int | str | None

    unit: str | None = None

    quality: str | None = None


class SensorBatch(BaseModel):
    sensor_id: str

    asset_id: str | None = None

    measurements: list[
        SensorMeasurement
    ]

    metadata: dict[
        str,
        Any
    ] = Field(
        default_factory=dict
    )


class ForecastPayload(BaseModel):
    model_name: str

    model_version: str | None = None

    entity_id: str | None = None
    metric: str

    generated_at: datetime | None = None
    forecast_for: datetime

    value: float | int

    unit: str | None = None

    lower_bound: float | None = None
    upper_bound: float | None = None

    metadata: dict[
        str,
        Any
    ] = Field(
        default_factory=dict
    )


class AnomalyPayload(BaseModel):
    model_name: str

    model_version: str | None = None

    entity_id: str | None = None
    metric: str

    timestamp: datetime

    anomaly_score: float

    is_anomaly: bool

    value: float | int | None = None
    unit: str | None = None

    metadata: dict[
        str,
        Any
    ] = Field(
        default_factory=dict
    )


class ParsedPayload(BaseModel):
    source: SourceMetadata

    event_type: KnowledgeEventType

    text: str | None = None

    tables: list[
        TableData
    ] = Field(
        default_factory=list
    )

    structured_data: dict[
        str,
        Any
    ] = Field(
        default_factory=dict
    )

    warnings: list[
        str
    ] = Field(
        default_factory=list
    )


class EntityCandidate(BaseModel):
    temp_id: str

    entity_type: str

    label: str | None = None

    external_id: str | None = None

    attributes: dict[
        str,
        Any
    ] = Field(
        default_factory=dict
    )


class FactCandidate(BaseModel):
    subject: str

    predicate: str

    value: Any

    unit: str | None = None

    datatype: str | None = None

    confidence: float | None = None


class RelationCandidate(BaseModel):
    subject: str

    predicate: str

    object: str

    confidence: float | None = None


class KnowledgeCandidate(BaseModel):
    source: SourceMetadata

    event_type: KnowledgeEventType

    entities: list[
        EntityCandidate
    ] = Field(
        default_factory=list
    )

    facts: list[
        FactCandidate
    ] = Field(
        default_factory=list
    )

    relations: list[
        RelationCandidate
    ] = Field(
        default_factory=list
    )

    raw: dict[
        str,
        Any
    ] = Field(
        default_factory=dict
    )

    warnings: list[
        str
    ] = Field(
        default_factory=list
    )
