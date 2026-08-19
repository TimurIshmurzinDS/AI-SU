from fastapi import (
    APIRouter,
    Depends,
)

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User
from backend.database.db import get_db

from backend.integrations.models import Integration
from backend.integrations.schemas import (
    IntegrationResponse,
)


router = APIRouter(
    prefix="/api/integrations",
    tags=["Integrations"],
)


@router.get(
    "",
    response_model=list[IntegrationResponse],
)
def list_integrations(
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    integrations = db.scalars(
        select(Integration)
        .where(
            Integration.user_id
            == current_user.id
        )
        .order_by(
            Integration.created_at.desc()
        )
    ).all()

    return integrations


@router.post(
    "/e-otinish/initialize",
    response_model=IntegrationResponse,
)
def initialize_e_otinish(
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    integration = db.scalar(
        select(Integration).where(
            Integration.user_id
            == current_user.id,

            Integration.provider
            == "e_otinish",
        )
    )

    if integration is None:
        integration = Integration(
            user_id=current_user.id,
            provider="e_otinish",
            status="disconnected",
        )

        db.add(integration)
        db.commit()
        db.refresh(integration)

    return integration
