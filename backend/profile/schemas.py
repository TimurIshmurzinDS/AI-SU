from pydantic import BaseModel, Field


class ProfileResponse(BaseModel):
    id: int
    email: str
    full_name: str | None
    role: str
    is_active: bool
    organization: str | None
    position: str | None
    phone: str | None


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(
        default=None,
        max_length=255,
    )

    organization: str | None = Field(
        default=None,
        max_length=255,
    )

    position: str | None = Field(
        default=None,
        max_length=255,
    )

    phone: str | None = Field(
        default=None,
        max_length=50,
    )
