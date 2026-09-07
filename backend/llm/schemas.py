from datetime import datetime

from pydantic import BaseModel, Field


class LlmPreferenceUpdate(BaseModel):
    provider: str = Field(pattern="^(anthropic|openai|ollama)$")
    model: str = Field(min_length=1, max_length=255)
    credential_id: int | None = None


class LlmPreferenceResponse(LlmPreferenceUpdate):
    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LlmModelItem(BaseModel):
    id: str
    provider: str


class LlmCatalogResponse(BaseModel):
    provider: str
    credential_id: int | None
    models: list[LlmModelItem]
    error: str | None = None
