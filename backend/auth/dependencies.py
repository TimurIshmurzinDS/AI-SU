import os

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from jwt import InvalidTokenError

from sqlalchemy.orm import Session

from backend.auth.models import User
from backend.auth.security import decode_access_token
from backend.database.db import get_db


oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login"
)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={
            "WWW-Authenticate": "Bearer"
        },
    )

    try:
        payload = decode_access_token(token)

        user_id = payload.get("sub")

        if user_id is None:
            raise credentials_exception

        user_id_int = int(user_id)

    except (
        InvalidTokenError,
        ValueError,
    ):
        raise credentials_exception

    user = db.get(User, user_id_int)

    if user is None:
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is inactive",
        )

    return user


def require_platform_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    configured = os.getenv(
        "PLATFORM_ADMIN_EMAILS",
        "",
    )
    allowed = {
        item.strip().lower()
        for item in configured.split(",")
        if item.strip()
    }
    if current_user.role != "admin" and current_user.email.lower() not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required",
        )
    return current_user
