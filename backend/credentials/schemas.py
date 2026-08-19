from datetime import datetime

from pydantic import (
    BaseModel,
    Field,
)


class CredentialCreateRequest(BaseModel):
    provider: str = Field(
        min_length=1,
        max_length=100,
    )

    name: str = Field(
        min_length=1,
        max_length=255,
    )

    secret: str = Field(
        min_length=1,
        max_length=10000,
    )


class CredentialUpdateRequest(BaseModel):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    secret: str | None = Field(
        default=None,
        min_length=1,
        max_length=10000,
    )


class CredentialResponse(BaseModel):
    id: int
    provider: str
    name: str
    masked_value: str
    created_at: datetime
    updated_at: datetime

    model_config = {
        "from_attributes": True
    }
