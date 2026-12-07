import os
import logging
from pathlib import Path

from backend.ingestion.routes import router as ingestion_router
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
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

from backend.database.db import engine
from backend.database.deployment_state import (
    deployment_readiness,
    optional_service_readiness,
)
from backend.analytics.routes import router as analytics_router
from backend.analytics.hydro_service import warm_reference_index
from backend.analytics.service import engine as dwh_engine
from backend.agent_hub.routes import router as agent_hub_router
from backend.agent_hub.scheduler import start_agent_scheduler, stop_agent_scheduler
from backend.gis.routes import router as gis_router
from backend.eo.routes import router as eo_router
from backend.weather.routes import router as weather_router
from backend.data_snapshot import read_snapshot
from backend.source_inventory import source_inventory
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
logger = logging.getLogger(__name__)


def _csv_setting(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


app = FastAPI(
    title="AI-Su API",
    description="Backend API for the AI-Su platform",
    version="0.2.0",
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
)



app.include_router(analytics_router)


app.add_middleware(
    CORSMiddleware,
    allow_origins=_csv_setting(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=_csv_setting("ALLOWED_HOSTS", "localhost,127.0.0.1"),
    www_redirect=False,
)
app.add_middleware(GZipMiddleware, minimum_size=1_000, compresslevel=6)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if IS_PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'self'; object-src 'none'; "
            "frame-ancestors 'none'; form-action 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; "
            "font-src 'self' data:; connect-src 'self'"
        )
    return response


app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(settings_router)
app.include_router(credentials_router)
app.include_router(integrations_router)
app.include_router(llm_router)
app.include_router(gis_router)
app.include_router(eo_router)
app.include_router(weather_router)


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
    from .runtime_version import runtime_build

    return {
        "status": "ok",
        "service": "AI-Su",
        "version": "0.2.0",
        **runtime_build(),
    }


@app.get(
    "/api/ready",
    tags=["System"],
)
def ready():
    from .runtime_version import runtime_build

    checks: dict[str, bool] = {
        "app_database": False,
        "dwh_database": False,
        **deployment_readiness(),
    }
    try:
        if not checks["migrations"] or not checks["artifact_store"]:
            raise RuntimeError("deployment bootstrap is incomplete")
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["app_database"] = True

        warehouse_engine = dwh_engine()
        try:
            with warehouse_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            checks["dwh_database"] = True
        finally:
            warehouse_engine.dispose()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "checks": checks},
        ) from exc

    return {"status": "ready", "checks": checks, **runtime_build()}


@app.get(
    "/api/ready/full",
    tags=["System"],
)
def ready_full():
    """Report optional full-profile health without making core unavailable."""

    import httpx

    core = ready()

    def probe(url: str) -> bool:
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            response = client.get(url)
        return response.status_code < 500

    optional = optional_service_readiness(probe)
    return {
        **core,
        "status": "ready" if all(optional.values()) else "degraded",
        "optional": optional,
    }


@app.get(
    "/",
    tags=["System"],
)
def root():
    frontend_index = FRONTEND_DIST / "index.html"
    if IS_PRODUCTION and frontend_index.is_file():
        return FileResponse(frontend_index)
    return {
        "service": "AI-Su API",
        "status": "running",
        "docs": None if IS_PRODUCTION else "/docs",
        "health": "/api/health",
    }

app.include_router(ingestion_router)

app.include_router(agent_hub_router)

@app.on_event("startup")
def _agent_hub_startup():
    import threading
    from concurrent.futures import ThreadPoolExecutor

    def _background_prewarm():
        from backend.analytics import hydropower_potential as hp
        from backend.analytics import map_service as msvc
        from backend.analytics import service as asvc
        from backend.weather import service as wsvc

        jobs = [
            ("dwh_catalog", asvc.catalog),
            ("weather_capabilities", wsvc.forecast_capabilities),
            ("national_hydrography", warm_reference_index),
            ("hydropower_basin_summary", hp.basin_hydropower_summary),
            ("map_features_7000", lambda: msvc.map_features(7000)),
            ("graph_summary", asvc.graph_summary),
            ("source_inventory", source_inventory),
        ]

        def _run_one(item):
            label, fn = item
            try:
                fn()
                logger.info("Prewarmed %s", label)
            except Exception:
                logger.debug("Prewarm skipped/failed for %s", label, exc_info=True)

        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="ai-su-warm") as pool:
            list(pool.map(_run_one, jobs))

    if os.getenv("DISABLE_STARTUP_PREWARM", "").strip().lower() not in {"1", "true", "yes"}:
        threading.Thread(target=_background_prewarm, name="ai-su-prewarm", daemon=True).start()
    start_agent_scheduler()


@app.on_event("shutdown")
def _agent_hub_shutdown():
    stop_agent_scheduler()


@app.get("/{frontend_path:path}", include_in_schema=False)
def production_frontend(frontend_path: str):
    """Serve the built SPA in production without shadowing any API route."""
    if not IS_PRODUCTION or not FRONTEND_DIST.is_dir():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    candidate = (FRONTEND_DIST / frontend_path).resolve()
    dist_root = FRONTEND_DIST.resolve()
    if candidate.is_file() and candidate.is_relative_to(dist_root):
        return FileResponse(candidate)
    if frontend_path.startswith("api/") or frontend_path in {
        "docs", "redoc", "openapi.json"
    }:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return FileResponse(FRONTEND_DIST / "index.html")
