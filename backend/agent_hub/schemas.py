from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


SAFE_ID = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$"
SafeIdentifier = Annotated[str, Field(pattern=SAFE_ID)]


class WaterMapSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["river", "reach", "hpp", "reservoir", "station", "lake", "other"]
    id: str = Field(pattern=SAFE_ID)
    canonical_entity_id: str | None = Field(default=None, pattern=SAFE_ID)
    reference_feature_id: str | None = Field(default=None, pattern=SAFE_ID)
    label: str | None = Field(default=None, max_length=300)


class WaterForecastContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(pattern=SAFE_ID)
    run_id: str = Field(pattern=SAFE_ID)
    variable_id: str = Field(pattern=SAFE_ID)
    valid_time: datetime


class WaterAgentContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    selection: WaterMapSelection
    basin_id: Literal[
        "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM", "NURA_SARYSU",
        "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
    ] | None = None
    region_id: str | None = Field(default=None, pattern=SAFE_ID)
    forecast: WaterForecastContext | None = None
    satellite_product_id: str | None = Field(default=None, pattern=r"^sat_[a-fA-F0-9]{24}$")
    active_layer_ids: list[SafeIdentifier] = Field(default_factory=list, max_length=32)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(
        min_length=3,
        max_length=12000,
    )
    title: str | None = Field(
        default=None,
        max_length=500,
    )
    thread_id: int | None = Field(
        default=None,
        ge=1,
    )
    model_provider: Literal[
        "claude",
        "ai_su_local",
    ] = "ai_su_local"
    water_context: WaterAgentContext | None = None


class DigestRequest(BaseModel):
    thread_id: int | None = Field(
        default=None,
        ge=1,
    )


class ThreadCreate(BaseModel):
    title: str | None = Field(
        default="Новый чат",
        max_length=180,
    )


class ThreadUpdate(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=180,
    )


class ScheduleUpdate(BaseModel):
    enabled: bool | None = None
    frequency: Literal[
        "daily",
        "every_n_days",
        "weekly",
        "biweekly",
        "monthly",
    ] | None = None
    interval_value: int | None = Field(
        default=None,
        ge=1,
        le=365,
    )
    weekday: int | None = Field(
        default=None,
        ge=0,
        le=6,
    )
    run_time: str | None = Field(
        default=None,
        pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$",
    )
    timezone: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
    )
    parser_mode: Literal[
        "changed_only",
        "full",
    ] | None = None
