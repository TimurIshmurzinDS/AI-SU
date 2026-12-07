import os

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.auth.dependencies import SESSION_COOKIE_NAME, get_current_user
from backend.auth.models import User
from backend.auth.password_reset import (
    GENERIC_MESSAGE,
    password_reset_mode,
    request_password_reset,
    reset_password,
    validate_reset_token,
)
from backend.auth.schemas import (
    AuthConfigResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    ResetPasswordResponse,
    ResetTokenValidationResponse,
    TokenResponse,
    UserResponse,
)
from backend.auth.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from backend.database.db import get_db


router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"],
)


def _registration_enabled() -> bool:
    configured = os.getenv("REGISTRATION_ENABLED")
    if configured is not None and configured.strip() != "":
        return configured.strip().lower() in {"1", "true", "yes", "on"}
    return True


def _session_cookie_secure() -> bool:
    configured = os.getenv("SESSION_COOKIE_SECURE")
    if configured is not None and configured.strip() != "":
        return configured.strip().lower() in {"1", "true", "yes", "on"}
    return os.getenv("APP_ENV", "development").strip().lower() == "production"


@router.get(
    "/config",
    response_model=AuthConfigResponse,
)
def auth_config():
    mode = password_reset_mode()
    return AuthConfigResponse(
        registration_enabled=_registration_enabled(),
        password_reset_available=mode != "unconfigured",
        password_reset_mode=mode,
        min_password_length=8,
        reset_password_min_length=12,
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    request: RegisterRequest,
    db: Session = Depends(get_db),
):
    if not _registration_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is disabled.",
        )
    email = request.email.lower().strip()

    existing_user = db.scalar(
        select(User).where(
            User.email == email
        )
    )

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User with this email already exists",
        )

    existing_count = db.scalar(select(func.count(User.id))) or 0
    assigned_role = "admin" if existing_count == 0 else "user"

    user = User(
        email=email,
        full_name=request.full_name,
        password_hash=hash_password(
            request.password
        ),
        role=assigned_role,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


@router.post(
    "/login",
    response_model=TokenResponse,
)
def login(
    request: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    email = request.email.lower().strip()

    user = db.scalar(
        select(User).where(
            User.email == email
        )
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )

    if not verify_password(
        request.password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is inactive",
        )

    token = create_access_token(
        user.id
    )

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=_session_cookie_secure(),
        samesite="lax",
        max_age=int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")) * 60,
        path="/",
    )

    return TokenResponse(
        access_token=token,
        user=user,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=_session_cookie_secure(),
        httponly=True,
        samesite="lax",
    )
    return None


@router.get(
    "/me",
    response_model=UserResponse,
)
def me(
    current_user: User = Depends(
        get_current_user
    ),
):
    return current_user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    request: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(request.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if request.current_password == request.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must differ from the current password",
        )
    current_user.password_hash = hash_password(request.new_password)
    db.add(current_user)
    db.commit()
    return None


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def forgot_password(
    request: ForgotPasswordRequest,
    db: Session = Depends(get_db),
):
    development_reset_url = request_password_reset(db, request.email)
    return ForgotPasswordResponse(
        message=GENERIC_MESSAGE,
        development_reset_url=development_reset_url,
    )


@router.get(
    "/reset-password/validate",
    response_model=ResetTokenValidationResponse,
)
def check_reset_token(
    token: str,
    db: Session = Depends(get_db),
):
    return ResetTokenValidationResponse(valid=validate_reset_token(db, token))


@router.post(
    "/reset-password",
    response_model=ResetPasswordResponse,
)
def apply_password_reset(
    request: ResetPasswordRequest,
    db: Session = Depends(get_db),
):
    reset_password(db, request.token, request.new_password)
    return ResetPasswordResponse(message="Password has been reset successfully")
