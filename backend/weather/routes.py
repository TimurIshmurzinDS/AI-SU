from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.auth.dependencies import get_current_user

from . import service


router = APIRouter(
    prefix="/api/weather",
    tags=["weather"],
    dependencies=[Depends(get_current_user)],
)


def _bbox(value: str) -> tuple[float, float, float, float]:
    try:
        result = tuple(float(item.strip()) for item in value.split(","))
    except ValueError as exc:
        raise HTTPException(400, "bbox must be west,south,east,north") from exc
    if len(result) != 4:
        raise HTTPException(400, "bbox must be west,south,east,north")
    return result  # type: ignore[return-value]


def _error(exc: Exception):
    if isinstance(exc, ValueError):
        raise HTTPException(400, str(exc)) from exc
    if isinstance(exc, FileNotFoundError):
        raise HTTPException(404, str(exc)) from exc
    raise exc


@router.get("/capabilities")
def capabilities():
    return service.forecast_capabilities()


@router.get("/tiles/{run_id}/{variable_id}/{valid_time}/{z}/{x}/{y}.png")
def tile(run_id: str, variable_id: str, valid_time: str, z: int, x: int, y: int):
    try:
        content = service.render_forecast_tile(run_id, variable_id, valid_time, z, x, y)
        etag = service.artifact_etag(run_id, variable_id, valid_time)
    except Exception as exc:
        return _error(exc)
    return Response(
        content=content,
        media_type="image/png",
        headers={"ETag": etag, "Cache-Control": "private, max-age=900"},
    )


@router.get("/vectors/{run_id}/{variable_id}/{valid_time}")
def vectors(
    run_id: str,
    variable_id: str,
    valid_time: str,
    bbox: str = Query(...),
    density: int = Query(30, ge=1, le=100),
):
    try:
        payload = service.wind_vectors(
            run_id, variable_id, valid_time, _bbox(bbox), density
        )
    except Exception as exc:
        return _error(exc)
    response = Response(
        content=json_dumps(payload),
        media_type="application/json",
        headers={"ETag": payload["etag"], "Cache-Control": "private, max-age=300"},
    )
    return response


def json_dumps(payload: dict) -> str:
    import json

    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
