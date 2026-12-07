from __future__ import annotations

import hashlib
import html
import os
import secrets
import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Literal
from urllib.parse import urlencode, urlsplit

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.auth.models import PasswordResetToken, User
from backend.auth.security import hash_password, verify_password


GENERIC_MESSAGE = (
    "If an account with this email exists, password reset instructions have been sent."
)


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _frontend_url() -> str:
    return os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")


def _smtp_configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip() and os.getenv("SMTP_FROM", "").strip())


def _development_mode() -> bool:
    configured = os.getenv("PASSWORD_RESET_DEV_MODE")
    if configured is not None and configured.strip() != "":
        return _as_bool(configured)

    # If SMTP is explicitly configured, prefer real email delivery.
    if _smtp_configured():
        return False

    # Make recovery usable out of the box on a local browser without SMTP.
    return urlsplit(_frontend_url()).hostname in {"localhost", "127.0.0.1"}


def password_reset_mode() -> Literal["smtp", "local_link", "unconfigured"]:
    if _development_mode():
        return "local_link"
    if _smtp_configured():
        return "smtp"
    return "unconfigured"


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _reset_url(token: str) -> str:
    return f"{_frontend_url()}/reset-password?{urlencode({'token': token})}"


def _send_reset_email(recipient: str, reset_url: str) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("SMTP_FROM", "").strip()
    if not host or not sender:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset email delivery is not configured",
        )

    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    use_ssl = _as_bool(os.getenv("SMTP_USE_SSL"))
    use_starttls = _as_bool(os.getenv("SMTP_STARTTLS"), default=not use_ssl)

    message = EmailMessage()
    message["Subject"] = "AI-SU — Password Reset"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        "Use this link to set a new AI-SU password. The link expires in 30 minutes:\n\n"
        f"{reset_url}\n\nIf you did not request this, ignore this message."
    )
    escaped_url = html.escape(reset_url, quote=True)
    message.add_alternative(
        "<p>Use the link below to set a new AI-SU password.</p>"
        f'<p><a href="{escaped_url}">Reset password</a></p>'
        "<p>The link expires in 30 minutes. If you did not request this, "
        "ignore this message.</p>",
        subtype="html",
    )

    smtp_class = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
    try:
        with smtp_class(host, port, timeout=15) as smtp:
            if use_starttls and not use_ssl:
                smtp.starttls()
            if username:
                smtp.login(username, password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset email could not be sent",
        ) from exc


def request_password_reset(db: Session, email: str) -> str | None:
    development_mode = _development_mode()
    if not development_mode and not _smtp_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset email delivery is not configured",
        )

    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    raw_token = secrets.token_urlsafe(48)
    reset_url = _reset_url(raw_token)

    if user is None or not user.is_active:
        # In local development return an equally shaped, deliberately invalid URL
        # so the endpoint does not reveal whether an email is registered.
        return reset_url if development_mode else None

    now = datetime.now(UTC)
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    reset_token = PasswordResetToken(
        user_id=user.id,
        token_hash=_token_hash(raw_token),
        expires_at=now
        + timedelta(minutes=int(os.getenv("PASSWORD_RESET_EXPIRE_MINUTES", "30"))),
    )
    db.add(reset_token)
    db.commit()

    if development_mode:
        return reset_url

    try:
        _send_reset_email(user.email, reset_url)
    except HTTPException:
        reset_token.used_at = datetime.now(UTC)
        db.add(reset_token)
        db.commit()
        raise
    return None


def validate_reset_token(db: Session, raw_token: str) -> bool:
    if not raw_token or len(raw_token) < 32 or len(raw_token) > 512:
        return False
    reset_token = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == _token_hash(raw_token)
        )
    )
    if reset_token is None or reset_token.used_at is not None:
        return False
    expires_at = reset_token.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        return False
    user = db.get(User, reset_token.user_id)
    return user is not None and bool(user.is_active)


def reset_password(db: Session, raw_token: str, new_password: str) -> None:
    reset_token = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == _token_hash(raw_token)
        )
    )
    invalid = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Password reset link is invalid or has expired",
    )
    if reset_token is None or reset_token.used_at is not None:
        raise invalid

    expires_at = reset_token.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise invalid

    user = db.get(User, reset_token.user_id)
    if user is None or not user.is_active:
        raise invalid
    if verify_password(new_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must differ from the current password",
        )

    now = datetime.now(UTC)
    user.password_hash = hash_password(new_password)
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    db.add(user)
    db.commit()
