from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User
from backend.credentials.crypto import decrypt_secret
from backend.database.db import get_db

from .models import UserLlmPreference
from .schemas import LlmCatalogResponse, LlmModelItem, LlmPreferenceResponse, LlmPreferenceUpdate
from .service import list_provider_models, owned_credential, project_anthropic_key
import httpx


router = APIRouter(prefix="/api/llm", tags=["LLM"])


@router.get("/preference", response_model=LlmPreferenceResponse | None)
def get_preference(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    preference = db.scalar(
        select(UserLlmPreference).where(
            UserLlmPreference.user_id == current_user.id
        )
    )
    # Ignore legacy OpenAI/Ollama preferences. Application inference is
    # intentionally Anthropic-only; the UI will offer the project default.
    if preference is not None and preference.provider != "anthropic":
        return None
    return preference


@router.put("/preference", response_model=LlmPreferenceResponse)
def set_preference(
    request: LlmPreferenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    provider = request.provider.lower()
    try:
        owned_credential(db, current_user.id, request.credential_id, provider)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if provider == "anthropic" and request.credential_id is None and not project_anthropic_key():
        raise HTTPException(status_code=400, detail="Project Anthropic API key is not configured")
    item = db.scalar(select(UserLlmPreference).where(UserLlmPreference.user_id == current_user.id))
    if item is None:
        item = UserLlmPreference(user_id=current_user.id)
    item.provider = provider
    item.model = request.model.strip()
    item.credential_id = request.credential_id
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/catalog", response_model=LlmCatalogResponse)
def catalog(
    provider: str,
    credential_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    provider = provider.lower().strip()
    if provider != "anthropic":
        raise HTTPException(status_code=400, detail="Unsupported LLM provider")
    try:
        credential = owned_credential(db, current_user.id, credential_id, provider)
        secret = decrypt_secret(credential.encrypted_secret) if credential else (
            project_anthropic_key() if provider == "anthropic" else None)
        models = list_provider_models(provider, secret)
    except httpx.HTTPStatusError as exc:
        error = "LLM_AUTHENTICATION_FAILED" if exc.response.status_code in {401, 403} else "PROVIDER_HTTP_ERROR"
        return LlmCatalogResponse(provider=provider, credential_id=credential_id,
                                  models=[], error=error)
    except Exception:
        return LlmCatalogResponse(
            provider=provider,
            credential_id=credential_id,
            models=[],
            error=f"Could not load the {provider} model catalog.",
        )
    return LlmCatalogResponse(
        provider=provider,
        credential_id=credential_id,
        models=[LlmModelItem(id=item, provider=provider) for item in models],
    )


@router.get("/health")
def health(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    preference = db.scalar(select(UserLlmPreference).where(UserLlmPreference.user_id == current_user.id))
    if preference is not None and preference.provider != "anthropic":
        preference = None
    provider = preference.provider if preference else "anthropic"
    credential_id = preference.credential_id if preference else None
    model = preference.model if preference else None
    secret = None
    credential_source = "personal" if credential_id else "project_env"
    try:
        credential = owned_credential(db, current_user.id, credential_id, provider)
        secret = decrypt_secret(credential.encrypted_secret) if credential else project_anthropic_key()
        if not secret:
            return {"provider": provider, "model": model, "credential_source": credential_source,
                    "credential_present": False, "status": "CREDENTIAL_MISSING"}
        models = list_provider_models(provider, secret)
        model_available = model in models if model else None
        return {"provider": provider, "model": model, "credential_source": credential_source,
                "credential_present": bool(secret),
                "status": "MODEL_UNAVAILABLE" if model_available is False else "READY",
                "model_available": model_available}
    except httpx.HTTPStatusError as exc:
        state = "LLM_AUTHENTICATION_FAILED" if exc.response.status_code in {401, 403} else "PROVIDER_HTTP_ERROR"
    except Exception:
        state = "PROVIDER_NETWORK_ERROR"
    return {"provider": provider, "model": model, "credential_source": credential_source,
            "credential_present": bool(secret), "status": state}
