from backend.ingestion.routes import router as ingestion_router
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.auth import models as auth_models
from backend.credentials import models as credential_models
from backend.integrations import models as integration_models
from backend.profile import models as profile_models
from backend.settings import models as settings_models
from backend.llm import models as llm_models

from backend.auth.routes import router as auth_router
from backend.credentials.routes import router as credentials_router
from backend.integrations.routes import router as integrations_router
from backend.profile.routes import router as profile_router
from backend.settings.routes import router as settings_router
from backend.llm.routes import router as llm_router

from backend.database.db import Base, apply_safe_migrations, engine
from backend.analytics.routes import router as analytics_router
from backend.agent_hub.routes import router as agent_hub_router
from backend.agent_hub.scheduler import start_agent_scheduler, stop_agent_scheduler
from backend.gis.routes import router as gis_router
from backend.eo.routes import router as eo_router
from backend.data_snapshot import read_snapshot
from backend.source_inventory import source_inventory


app = FastAPI(
    title="AI Energy KZ API",
    description="Backend API for AI Energy KZ platform",
    version="0.2.0",
)



app.include_router(analytics_router)
Base.metadata.create_all(
    bind=engine
)
apply_safe_migrations()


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
app.include_router(llm_router)
app.include_router(gis_router)
app.include_router(eo_router)


@app.get("/api/data/snapshot", tags=["Data"])
def data_snapshot():
    return read_snapshot()


@app.get("/api/data/sources", tags=["Data"])
def data_sources():
    return {"sources": source_inventory()}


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

app.include_router(ingestion_router)

app.include_router(agent_hub_router)

@app.on_event("startup")
def _agent_hub_startup():
    start_agent_scheduler()


@app.on_event("shutdown")
def _agent_hub_shutdown():
    stop_agent_scheduler()
