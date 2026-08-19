$ErrorActionPreference = "Stop"

$root = Get-Location

Write-Host "Project root: $root"

$folders = @(
    "backend\profile",
    "backend\settings",
    "backend\credentials",
    "backend\integrations"
)

foreach ($folder in $folders) {
    $path = Join-Path $root $folder

    if (-not (Test-Path $path)) {
        New-Item -ItemType Directory -Path $path -Force | Out-Null
        Write-Host "Created folder: $folder"
    }
}

# ============================================================
# backend/profile/__init__.py
# ============================================================

@'
'@ | Set-Content -Encoding UTF8 "backend\profile\__init__.py"

# ============================================================
# backend/profile/models.py
# ============================================================

@'
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.db import Base


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        unique=True,
        nullable=False,
        index=True,
    )

    organization: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    position: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    phone: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
'@ | Set-Content -Encoding UTF8 "backend\profile\models.py"

# ============================================================
# backend/profile/schemas.py
# ============================================================

@'
from pydantic import BaseModel, Field


class ProfileResponse(BaseModel):
    id: int
    email: str
    full_name: str | None
    role: str
    is_active: bool
    organization: str | None
    position: str | None
    phone: str | None


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(
        default=None,
        max_length=255,
    )

    organization: str | None = Field(
        default=None,
        max_length=255,
    )

    position: str | None = Field(
        default=None,
        max_length=255,
    )

    phone: str | None = Field(
        default=None,
        max_length=50,
    )
'@ | Set-Content -Encoding UTF8 "backend\profile\schemas.py"

# ============================================================
# backend/profile/routes.py
# ============================================================

@'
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
'@ | Set-Content -Encoding UTF8 "backend\profile\routes.py"

# ============================================================
# backend/settings/__init__.py
# ============================================================

@'
'@ | Set-Content -Encoding UTF8 "backend\settings\__init__.py"

# ============================================================
# backend/settings/models.py
# ============================================================

@'
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    String,
    func,
)

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from backend.database.db import Base


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        unique=True,
        nullable=False,
        index=True,
    )

    language: Mapped[str] = mapped_column(
        String(10),
        default="ru",
        nullable=False,
    )

    theme: Mapped[str] = mapped_column(
        String(20),
        default="dark",
        nullable=False,
    )

    critical_alerts: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    ai_agent_events: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
'@ | Set-Content -Encoding UTF8 "backend\settings\models.py"

# ============================================================
# backend/settings/schemas.py
# ============================================================

@'
from typing import Literal

from pydantic import BaseModel


class UserSettingsResponse(BaseModel):
    language: str
    theme: str
    critical_alerts: bool
    ai_agent_events: bool


class UserSettingsUpdateRequest(BaseModel):
    language: Literal[
        "ru",
        "kk",
        "en",
    ] | None = None

    theme: Literal[
        "light",
        "dark",
    ] | None = None

    critical_alerts: bool | None = None
    ai_agent_events: bool | None = None
'@ | Set-Content -Encoding UTF8 "backend\settings\schemas.py"

# ============================================================
# backend/settings/routes.py
# ============================================================

@'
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
'@ | Set-Content -Encoding UTF8 "backend\settings\routes.py"

# ============================================================
# backend/credentials/__init__.py
# ============================================================

@'
'@ | Set-Content -Encoding UTF8 "backend\credentials\__init__.py"

# ============================================================
# backend/credentials/models.py
# ============================================================

@'
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Text,
    func,
)

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from backend.database.db import Base


class Credential(Base):
    __tablename__ = "credentials"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    provider: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    encrypted_secret: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    masked_value: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
'@ | Set-Content -Encoding UTF8 "backend\credentials\models.py"

# ============================================================
# backend/credentials/crypto.py
# ============================================================

@'
import os

from cryptography.fernet import Fernet
from dotenv import load_dotenv


load_dotenv()


ENCRYPTION_KEY = os.getenv(
    "CREDENTIAL_ENCRYPTION_KEY"
)

if not ENCRYPTION_KEY:
    raise RuntimeError(
        "CREDENTIAL_ENCRYPTION_KEY is not configured"
    )


fernet = Fernet(
    ENCRYPTION_KEY.encode()
)


def encrypt_secret(
    secret: str,
) -> str:
    return (
        fernet
        .encrypt(secret.encode())
        .decode()
    )


def decrypt_secret(
    encrypted_secret: str,
) -> str:
    return (
        fernet
        .decrypt(
            encrypted_secret.encode()
        )
        .decode()
    )


def mask_secret(
    secret: str,
) -> str:
    if len(secret) <= 8:
        return "••••••••"

    return (
        secret[:4]
        + "••••••••"
        + secret[-4:]
    )
'@ | Set-Content -Encoding UTF8 "backend\credentials\crypto.py"

# ============================================================
# backend/credentials/schemas.py
# ============================================================

@'
from datetime import datetime

from pydantic import (
    BaseModel,
    Field,
)


class CredentialCreateRequest(BaseModel):
    provider: str = Field(
        min_length=1,
        max_length=100,
    )

    name: str = Field(
        min_length=1,
        max_length=255,
    )

    secret: str = Field(
        min_length=1,
        max_length=10000,
    )


class CredentialUpdateRequest(BaseModel):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    secret: str | None = Field(
        default=None,
        min_length=1,
        max_length=10000,
    )


class CredentialResponse(BaseModel):
    id: int
    provider: str
    name: str
    masked_value: str
    created_at: datetime
    updated_at: datetime

    model_config = {
        "from_attributes": True
    }
'@ | Set-Content -Encoding UTF8 "backend\credentials\schemas.py"

# ============================================================
# backend/credentials/routes.py
# ============================================================

@'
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
'@ | Set-Content -Encoding UTF8 "backend\credentials\routes.py"

# ============================================================
# backend/integrations/__init__.py
# ============================================================

@'
'@ | Set-Content -Encoding UTF8 "backend\integrations\__init__.py"

# ============================================================
# backend/integrations/models.py
# ============================================================

@'
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Text,
    func,
)

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from backend.database.db import Base


class Integration(Base):
    __tablename__ = "integrations"

    id: Mapped[int] = mapped_column(
        primary_key=True,
        index=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    provider: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="disconnected",
        nullable=False,
    )

    external_account_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    metadata_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
'@ | Set-Content -Encoding UTF8 "backend\integrations\models.py"

# ============================================================
# backend/integrations/schemas.py
# ============================================================

@'
from datetime import datetime

from pydantic import BaseModel


class IntegrationResponse(BaseModel):
    id: int
    provider: str
    status: str
    external_account_id: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {
        "from_attributes": True
    }
'@ | Set-Content -Encoding UTF8 "backend\integrations\schemas.py"

# ============================================================
# backend/integrations/routes.py
# ============================================================

@'
from fastapi import (
    APIRouter,
    Depends,
)

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User
from backend.database.db import get_db

from backend.integrations.models import Integration
from backend.integrations.schemas import (
    IntegrationResponse,
)


router = APIRouter(
    prefix="/api/integrations",
    tags=["Integrations"],
)


@router.get(
    "",
    response_model=list[IntegrationResponse],
)
def list_integrations(
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    integrations = db.scalars(
        select(Integration)
        .where(
            Integration.user_id
            == current_user.id
        )
        .order_by(
            Integration.created_at.desc()
        )
    ).all()

    return integrations


@router.post(
    "/e-otinish/initialize",
    response_model=IntegrationResponse,
)
def initialize_e_otinish(
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    integration = db.scalar(
        select(Integration).where(
            Integration.user_id
            == current_user.id,

            Integration.provider
            == "e_otinish",
        )
    )

    if integration is None:
        integration = Integration(
            user_id=current_user.id,
            provider="e_otinish",
            status="disconnected",
        )

        db.add(integration)
        db.commit()
        db.refresh(integration)

    return integration
'@ | Set-Content -Encoding UTF8 "backend\integrations\routes.py"

# ============================================================
# backend/api.py
# ============================================================

@'
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.auth import models as auth_models
from backend.credentials import models as credential_models
from backend.integrations import models as integration_models
from backend.profile import models as profile_models
from backend.settings import models as settings_models

from backend.auth.routes import router as auth_router
from backend.credentials.routes import router as credentials_router
from backend.integrations.routes import router as integrations_router
from backend.profile.routes import router as profile_router
from backend.settings.routes import router as settings_router

from backend.database.db import Base, engine


app = FastAPI(
    title="AI Energy KZ API",
    description="Backend API for AI Energy KZ platform",
    version="0.2.0",
)


Base.metadata.create_all(
    bind=engine
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(settings_router)
app.include_router(credentials_router)
app.include_router(integrations_router)


@app.get(
    "/api/health",
    tags=["System"],
)
def health():
    return {
        "status": "ok",
        "service": "AI Energy KZ",
        "version": "0.2.0",
    }


class ChatRequest(BaseModel):
    message: str
    agent_id: str = "energy-analyst"


class ChatResponse(BaseModel):
    answer: str
    confidence: float
    sources: list[str]


@app.post(
    "/api/agent/chat",
    response_model=ChatResponse,
    tags=["AI Agents"],
)
def agent_chat(
    request: ChatRequest,
):
    return ChatResponse(
        answer=(
            f"Получен запрос: «{request.message}». "
            f"Запрос обрабатывается агентом "
            f"'{request.agent_id}'. "
            "Это демонстрационный ответ "
            "AI Energy KZ backend."
        ),
        confidence=0.94,
        sources=[
            "Energy Data Lake",
            "Knowledge Graph",
            "Technical Documents",
        ],
    )


@app.get(
    "/",
    tags=["System"],
)
def root():
    return {
        "service": "AI Energy KZ API",
        "status": "running",
        "docs": "/docs",
        "health": "/api/health",
    }
'@ | Set-Content -Encoding UTF8 "backend\api.py"

Write-Host ""
Write-Host "=============================================="
Write-Host "Backend modules created successfully."
Write-Host "=============================================="
Write-Host ""
Write-Host "Created:"
Write-Host "  backend/profile"
Write-Host "  backend/settings"
Write-Host "  backend/credentials"
Write-Host "  backend/integrations"
Write-Host "  backend/api.py"
Write-Host ""
Write-Host "IMPORTANT:"
Write-Host "1. Install cryptography:"
Write-Host "   pip install cryptography"
Write-Host ""
Write-Host "2. Add CREDENTIAL_ENCRYPTION_KEY to .env"
Write-Host ""
Write-Host "3. Check SQLAlchemy metadata:"
Write-Host '   python -c "from backend.api import Base; print(Base.metadata.tables.keys())"'
Write-Host ""
Write-Host "4. Check PostgreSQL tables:"
Write-Host '   docker exec -it ai-energy-postgres psql -U ai_energy -d ai_energy -c "\dt"'
Write-Host ""