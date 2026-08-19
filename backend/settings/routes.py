from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User
from backend.database.db import get_db

from backend.settings.models import UserSettings
from backend.settings.schemas import (
    UserSettingsResponse,
    UserSettingsUpdateRequest,
)


router = APIRouter(
    prefix="/api/settings",
    tags=["Settings"],
)


def get_or_create_settings(
    db: Session,
    user: User,
) -> UserSettings:
    settings = db.scalar(
        select(UserSettings).where(
            UserSettings.user_id == user.id
        )
    )

    if settings is None:
        settings = UserSettings(
            user_id=user.id,
        )

        db.add(settings)
        db.commit()
        db.refresh(settings)

    return settings


@router.get(
    "",
    response_model=UserSettingsResponse,
)
def get_settings(
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    settings = get_or_create_settings(
        db,
        current_user,
    )

    return settings


@router.patch(
    "",
    response_model=UserSettingsResponse,
)
def update_settings(
    request: UserSettingsUpdateRequest,
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    settings = get_or_create_settings(
        db,
        current_user,
    )

    data = request.model_dump(
        exclude_unset=True
    )

    for field, value in data.items():
        setattr(
            settings,
            field,
            value,
        )

    db.commit()
    db.refresh(settings)

    return settings
