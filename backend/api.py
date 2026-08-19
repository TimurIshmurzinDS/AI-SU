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
            f"РџРѕР»СѓС‡РµРЅ Р·Р°РїСЂРѕСЃ: В«{request.message}В». "
            f"Р—Р°РїСЂРѕСЃ РѕР±СЂР°Р±Р°С‚С‹РІР°РµС‚СЃСЏ Р°РіРµРЅС‚РѕРј "
            f"'{request.agent_id}'. "
            "Р­С‚Рѕ РґРµРјРѕРЅСЃС‚СЂР°С†РёРѕРЅРЅС‹Р№ РѕС‚РІРµС‚ "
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
