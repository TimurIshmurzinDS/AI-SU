from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User
from backend.database.db import get_db

from backend.profile.models import UserProfile
from backend.profile.schemas import (
    ProfileResponse,
    ProfileUpdateRequest,
)


router = APIRouter(
    prefix="/api/profile",
    tags=["Profile"],
)


def get_or_create_profile(
    db: Session,
    user: User,
) -> UserProfile:
    profile = db.scalar(
        select(UserProfile).where(
            UserProfile.user_id == user.id
        )
    )

    if profile is None:
        profile = UserProfile(
            user_id=user.id,
        )

        db.add(profile)
        db.commit()
        db.refresh(profile)

    return profile


@router.get(
    "",
    response_model=ProfileResponse,
)
def get_profile(
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    profile = get_or_create_profile(
        db,
        current_user,
    )

    return ProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
        is_active=current_user.is_active,
        organization=profile.organization,
        position=profile.position,
        phone=profile.phone,
    )


@router.patch(
    "",
    response_model=ProfileResponse,
)
def update_profile(
    request: ProfileUpdateRequest,
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    profile = get_or_create_profile(
        db,
        current_user,
    )

    if request.full_name is not None:
        current_user.full_name = (
            request.full_name.strip() or None
        )

    if request.organization is not None:
        profile.organization = (
            request.organization.strip() or None
        )

    if request.position is not None:
        profile.position = (
            request.position.strip() or None
        )

    if request.phone is not None:
        profile.phone = (
            request.phone.strip() or None
        )

    db.commit()

    db.refresh(current_user)
    db.refresh(profile)

    return ProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
        is_active=current_user.is_active,
        organization=profile.organization,
        position=profile.position,
        phone=profile.phone,
    )
