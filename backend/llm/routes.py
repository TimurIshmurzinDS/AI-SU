from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User
from backend.credentials.crypto import decrypt_secret
from backend.database.db import get_db

from .models import UserLlmPreference
from .schemas import LlmCatalogResponse, LlmModelItem, LlmPreferenceResponse, LlmPreferenceUpdate
from .service import list_provider_models, owned_credential


router = APIRouter(prefix="/api/llm", tags=["LLM"])


@router.get("/preference", response_model=LlmPreferenceResponse | None)
def get_preference(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return db.scalar(select(UserLlmPreference).where(UserLlmPreference.user_id == current_user.id))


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
    if provider in {"anthropic", "openai"} and request.credential_id is None:
        raise HTTPException(status_code=400, detail="A personal API credential is required")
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
    if provider not in {"anthropic", "openai", "ollama"}:
        raise HTTPException(status_code=400, detail="Unsupported LLM provider")
    try:
        credential = owned_credential(db, current_user.id, credential_id, provider)
        secret = decrypt_secret(credential.encrypted_secret) if credential else None
        models = list_provider_models(provider, secret)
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
