
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Body

from backend.auth.dependencies import get_current_user
from . import service
from . import map_service

router = APIRouter(
    prefix="/api/analytics",
    tags=["analytics"],
    dependencies=[Depends(get_current_user)],
)

logger = logging.getLogger(__name__)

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
