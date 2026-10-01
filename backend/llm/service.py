from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.credentials.crypto import decrypt_secret
from backend.credentials.models import Credential

from .models import UserLlmPreference


PROVIDERS = {"anthropic"}
PROJECT_ENV = Path(__file__).resolve().parents[2] / ".env"


def project_anthropic_key() -> str | None:
    """Use the current project file rather than a possibly stale process env."""
    secret = str(dotenv_values(PROJECT_ENV).get("ANTHROPIC_API_KEY") or "").strip()
    return secret or os.getenv("ANTHROPIC_API_KEY", "").strip() or None


def project_claude_model() -> str | None:
    model = str(dotenv_values(PROJECT_ENV).get("CLAUDE_MODEL") or "").strip()
    return model or os.getenv("CLAUDE_MODEL", "").strip() or None


def owned_credential(
    db: Session, user_id: int, credential_id: int | None, provider: str
) -> Credential | None:
    if credential_id is None:
        return None
    credential = db.scalar(
        select(Credential).where(
            Credential.id == credential_id,
            Credential.user_id == user_id,
        )
    )
    if credential is None or credential.provider.lower() != provider:
        raise ValueError("Credential does not belong to this user or provider")
    return credential


def list_provider_models(provider: str, secret: str | None) -> list[str]:
    timeout = httpx.Timeout(12.0)
    if provider == "anthropic":
        if not secret:
            raise ValueError("Anthropic credential is required")
        response = httpx.get(
            "https://api.anthropic.com/v1/models",
            headers={"x-api-key": secret, "anthropic-version": "2023-06-01"},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        return sorted({
            str(item["id"])
            for item in payload.get("data", [])
            if item.get("id") and str(item["id"]).startswith("claude-")
        })
    raise ValueError("Unsupported LLM provider")


def resolve_user_runtime(db: Session, user_id: int) -> Any | None:
    preference = db.scalar(
        select(UserLlmPreference).where(UserLlmPreference.user_id == user_id)
    )
    if preference is None:
        return None

    if preference.provider != "anthropic":
        return None

    credential = owned_credential(
        db, user_id, preference.credential_id, preference.provider
    )
    secret = decrypt_secret(credential.encrypted_secret) if credential else project_anthropic_key()

    from backend.agent_hub.decision_pipeline import AnthropicRuntime

    return AnthropicRuntime(model=preference.model, api_key=secret)
