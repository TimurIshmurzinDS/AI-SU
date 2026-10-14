
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Body
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.models import User
from backend.database.db import get_db
from backend.settings.routes import get_or_create_settings
from . import service
from . import map_service

router = APIRouter(
    prefix="/api/analytics",
    tags=["analytics"],
    dependencies=[Depends(get_current_user)],
)

logger = logging.getLogger(__name__)


class DashboardVisual(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(max_length=200)
    dataset: str = Field(max_length=128)
    chartType: Literal["bar", "line", "area", "scatter", "pie", "donut", "table", "kpi"]
    xField: str = Field(max_length=128)
    yField: str = Field(max_length=128)
    groupField: str = Field(max_length=128)
    aggregation: Literal["sum", "avg", "min", "max", "count", "count_distinct", "none"]
    limit: int = Field(ge=1, le=500)


class DashboardLayoutUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    visuals: list[DashboardVisual] = Field(max_length=20)


class DashboardLayoutResponse(BaseModel):
    version: Literal[1] = 1
    initialized: bool
    visuals: list[DashboardVisual]

def run(fn, *args, **kwargs):
    try:
        return {"ok": True, "data": fn(*args, **kwargs)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Analytics request failed")
        raise HTTPException(
            status_code=500,
            detail="Analytics data is temporarily unavailable.",
        ) from exc

@router.get("/overview")
def overview():
    return run(service.overview)

@router.get("/catalog")
def catalog():
    return run(service.catalog)

@router.get("/relationships")
def relationships():
    return run(service.relationships)

@router.get("/datasets/{dataset}/profile")
def profile(dataset: str):
    return run(service.dataset_profile, dataset)

@router.get("/datasets/{dataset}/rows")
def rows(dataset: str, limit: int = Query(80, ge=1, le=500), offset: int = Query(0, ge=0)):
    return run(service.dataset_rows, dataset, limit, offset)

@router.post("/query")
def query(payload: dict = Body(...)):
    return run(service.execute_query, payload)


@router.get("/dashboard", response_model=DashboardLayoutResponse)
def dashboard_layout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_or_create_settings(db, current_user)
    return DashboardLayoutResponse(
        initialized=settings.analytics_visuals is not None,
        visuals=settings.analytics_visuals or [],
    )


@router.put("/dashboard", response_model=DashboardLayoutResponse)
def update_dashboard_layout(
    request: DashboardLayoutUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_or_create_settings(db, current_user)
    settings.analytics_visuals = [visual.model_dump() for visual in request.visuals]
    db.add(settings)
    db.commit()
    db.refresh(settings)
    return DashboardLayoutResponse(
        initialized=True,
        visuals=settings.analytics_visuals or [],
    )

@router.get("/graph")
def graph():
    return run(service.graph_summary)

@router.get("/graph/explorer")
def graph_explorer(limit: int = Query(400, ge=10, le=1000)):
    return run(service.graph_explorer, limit)

@router.get("/graph/entity")
def graph_entity(iri: str = Query(...)):
    return run(service.graph_entity, iri)


@router.get("/graph/neighborhood")
def graph_neighborhood(
    iri: str = Query(...),
    limit: int = Query(120, ge=10, le=500),
    depth: int = Query(1, ge=1, le=2),
):
    return run(service.graph_neighborhood, iri, limit, depth)


@router.get("/graph/search")
def graph_search(
    q: str = Query(..., min_length=2, max_length=100),
    limit: int = Query(20, ge=1, le=30),
    entity_type: str | None = Query(None),
):
    return run(service.graph_search, q, limit, entity_type)


@router.get("/graph/entity/observations")
def graph_entity_observations(
    iri: str = Query(...),
    limit: int = Query(60, ge=1, le=300),
):
    return run(service.hydropost_observations, iri, limit)


@router.get("/map/features")
def map_features(
    limit: int = Query(
        default=7000,
        ge=1,
        le=10000,
    ),
):
    return run(
        map_service.map_features,
        limit,
    )


@router.get("/map/reference-hydrography")
def reference_hydrography(
    limit: int = Query(default=20_000, ge=1, le=20_000),
    tolerance: float = Query(default=0.0015, ge=0, le=0.01),
):
    return run(map_service.reference_hydrography, limit, tolerance)
