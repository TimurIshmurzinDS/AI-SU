import os

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from jwt import InvalidTokenError

from sqlalchemy.orm import Session

from backend.auth.models import User
from backend.auth.security import decode_access_token
from backend.database.db import get_db


oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login",
    auto_error=False,
)

SESSION_COOKIE_NAME = "ai_su_session"


def get_current_user(
    request: Request,
    bearer_token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={
            "WWW-Authenticate": "Bearer"
        },
    )

    token = bearer_token or request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise credentials_exception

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

    # Authentication is a short read.  Detach the fully-loaded scalar entity
    # and end that read transaction before the route starts expensive work
    # (forecast tiles can render concurrently for several seconds).  Without
    # this, FastAPI keeps one checked-out DB connection per response until the
    # dependency generator exits and a map view can exhaust the whole pool.
    db.expunge(user)
    db.rollback()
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
