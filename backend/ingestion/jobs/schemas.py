from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import (
    BaseModel,
    Field,
)


class IngestionJobStatus(
    str,
    Enum,
):
    PENDING = "pending"
    PROCESSING = "processing"
    REVIEW = "review"
    READY = "ready"
    COMPLETED = "completed"
    FAILED = "failed"


class IngestionMode(
    str,
    Enum,
):
    MANUAL = "manual"
    AUTOMATIC = "automatic"


class IngestionJobCreate(BaseModel):
    user_id: int | None = None

    source_type: str

    mode: IngestionMode = (
        IngestionMode.MANUAL
    )

    source_id: str | None = None

    filename: str | None = None

    path: str | None = None

    payload: dict[
        str,
        Any,
    ] | None = None

    metadata: dict[
        str,
        Any,
    ] = Field(
        default_factory=dict
    )


class IngestionJob(BaseModel):
    id: str

    user_id: int | None = None

    status: IngestionJobStatus

    mode: IngestionMode

    source_type: str

    source_id: str | None = None

    filename: str | None = None

    path: str | None = None

    created_at: datetime

    updated_at: datetime

    error: str | None = None

    result: dict[
        str,
        Any,
    ] | None = None

    metadata: dict[
        str,
        Any,
    ] = Field(
        default_factory=dict
    )
