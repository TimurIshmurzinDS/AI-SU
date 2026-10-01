from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DecisionRequest(BaseModel):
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
    ] = "claude"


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
