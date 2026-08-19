from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User

from backend.credentials.crypto import (
    encrypt_secret,
    mask_secret,
)

from backend.credentials.models import Credential

from backend.credentials.schemas import (
    CredentialCreateRequest,
    CredentialResponse,
    CredentialUpdateRequest,
)

from backend.database.db import get_db


router = APIRouter(
    prefix="/api/credentials",
    tags=["Credentials"],
)


@router.get(
    "",
    response_model=list[CredentialResponse],
)
def list_credentials(
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    credentials = db.scalars(
        select(Credential)
        .where(
            Credential.user_id
            == current_user.id
        )
        .order_by(
            Credential.created_at.desc()
        )
    ).all()

    return credentials


@router.post(
    "",
    response_model=CredentialResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_credential(
    request: CredentialCreateRequest,
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    provider = (
        request.provider
        .strip()
        .lower()
    )

    name = request.name.strip()
    secret = request.secret.strip()

    credential = Credential(
        user_id=current_user.id,
        provider=provider,
        name=name,
        encrypted_secret=encrypt_secret(secret),
        masked_value=mask_secret(secret),
    )

    db.add(credential)
    db.commit()
    db.refresh(credential)

    return credential


@router.patch(
    "/{credential_id}",
    response_model=CredentialResponse,
)
def update_credential(
    credential_id: int,
    request: CredentialUpdateRequest,
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    credential = db.scalar(
        select(Credential).where(
            Credential.id == credential_id,
            Credential.user_id == current_user.id,
        )
    )

    if credential is None:
        raise HTTPException(
            status_code=404,
            detail="Credential not found",
        )

    if request.name is not None:
        credential.name = (
            request.name.strip()
        )

    if request.secret is not None:
        secret = request.secret.strip()

        credential.encrypted_secret = (
            encrypt_secret(secret)
        )

        credential.masked_value = (
            mask_secret(secret)
        )

    db.commit()
    db.refresh(credential)

    return credential


@router.delete(
    "/{credential_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_credential(
    credential_id: int,
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    credential = db.scalar(
        select(Credential).where(
            Credential.id == credential_id,
            Credential.user_id == current_user.id,
        )
    )

    if credential is None:
        raise HTTPException(
            status_code=404,
            detail="Credential not found",
        )

    db.delete(credential)
    db.commit()

    return None
