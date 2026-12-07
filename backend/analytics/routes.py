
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
from . import hydro_service
from . import explore as explore_service
from .assessment_routes import router as assessment_router

router = APIRouter(
    prefix="/api/analytics",
    tags=["analytics"],
    dependencies=[Depends(get_current_user)],
)

logger = logging.getLogger(__name__)
router.include_router(assessment_router)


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


@router.post("/explore")
def explore(payload: dict = Body(...)):
    return run(explore_service.explore, payload)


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


def _bbox_query(value: str) -> tuple[float, float, float, float]:
    try:
        values = tuple(float(item.strip()) for item in value.split(","))
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="bbox must be min_lon,min_lat,max_lon,max_lat",
        ) from exc
    if len(values) != 4:
        raise HTTPException(
            status_code=400,
            detail="bbox must be min_lon,min_lat,max_lon,max_lat",
        )
    return values


@router.get("/map/catalog")
def hydro_map_catalog():
    return run(hydro_service.map_catalog)


@router.get("/map/features/v2")
def hydro_map_features(
    bbox: str = Query(..., description="min_lon,min_lat,max_lon,max_lat"),
    zoom: int = Query(6, ge=4, le=18),
    categories: str | None = Query(None),
    basin_id: str | None = Query(None),
    region_id: str | None = Query(None),
    limit: int = Query(2_000, ge=1, le=5_000),
):
    category_set = {
        item.strip() for item in (categories or "").split(",") if item.strip()
    } or None
    return run(
        hydro_service.map_features,
        bbox=_bbox_query(bbox),
        zoom=zoom,
        categories=category_set,
        basin_id=basin_id,
        region_id=region_id,
        limit=limit,
    )


@router.get("/map/hydro-search")
def hydro_map_search(
    q: str = Query("", max_length=100),
    categories: str | None = Query(None),
    basin_id: str | None = Query(None),
    offset: int = Query(0, ge=0, le=100_000),
    limit: int = Query(80, ge=1, le=200),
):
    category_set = {
        item.strip() for item in (categories or "").split(",") if item.strip()
    } or None
    return run(
        hydro_service.search_reference_features,
        query=q,
        categories=category_set,
        basin_id=basin_id,
        offset=offset,
        limit=limit,
    )


@router.get("/map/river-at-point")
def river_at_point(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    max_distance_m: float = Query(1_500, ge=1, le=50_000),
    reference_feature_id: str | None = Query(None, max_length=256),
):
    return run(hydro_service.river_at_point, lat, lon, max_distance_m,
               reference_feature_id=reference_feature_id)


@router.get("/hydro/entities/{entity_id}/profile")
def hydro_entity_profile(entity_id: str):
    return run(hydro_service.hydro_entity_profile, entity_id)


@router.get("/map/object-relations")
def map_object_relations(
    entity_id: str | None = Query(None, max_length=256),
    reference_feature_id: str | None = Query(None, max_length=256),
    radius_m: float = Query(1500, ge=1, le=5000),
    limit: int = Query(20, ge=1, le=50),
):
    from .object_relations import object_relations
    return run(object_relations, entity_id, reference_feature_id, radius_m, limit)


@router.get("/hydro/entities/{entity_id}/network")
def hydro_entity_network(entity_id: str):
    return run(hydro_service.hydro_entity_network, entity_id)


@router.get("/hydro/entities/{entity_id}/observations")
def hydro_entity_observations(
    entity_id: str,
    parameter: str | None = Query(None, max_length=128),
    start: str | None = Query(None, max_length=10),
    end: str | None = Query(None, max_length=10),
):
    return run(
        hydro_service.hydro_entity_observations,
        entity_id,
        parameter,
        start,
        end,
    )
