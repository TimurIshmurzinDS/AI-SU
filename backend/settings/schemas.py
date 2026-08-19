from typing import Literal

from pydantic import BaseModel


class UserSettingsResponse(BaseModel):
    language: str
    theme: str
    critical_alerts: bool
    ai_agent_events: bool


class UserSettingsUpdateRequest(BaseModel):
    language: Literal[
        "ru",
        "kk",
        "en",
    ] | None = None

    theme: Literal[
        "light",
        "dark",
    ] | None = None

    critical_alerts: bool | None = None
    ai_agent_events: bool | None = None
