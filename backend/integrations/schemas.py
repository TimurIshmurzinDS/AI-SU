from datetime import datetime

from pydantic import BaseModel


class IntegrationResponse(BaseModel):
    id: int
    provider: str
    status: str
    external_account_id: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {
        "from_attributes": True
    }
