from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.auth.dependencies import get_current_user

from . import ai_su_ml, service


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


@router.get("/ml/summary")
def ml_summary():
    """AI-SU Hybrid Weather Fusion v4.0 ULTIMATE passport, Test 2025-2026 benchmarks, and alert totals."""
    return ai_su_ml.model_summary()


@router.get("/ml/stations")
def ml_stations(
    region: str | None = Query(default=None),
    macro_region: str | None = Query(default=None),
    basin_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
):
    """Station-level 24-component ML weather forecasts across all 139 Kazakhstan stations."""
    return ai_su_ml.list_station_forecasts(
        region=region,
        macro_region=macro_region,
        basin_only=basin_only,
        q=q,
        limit=limit,
    )


@router.get("/ml/forecast/{station_id}")
def ml_station_forecast(station_id: str):
    """Full 24-component ML weather forecast for a specific station_id."""
    try:
        return ai_su_ml.station_forecast(station_id)
    except Exception as exc:
        return _error(exc)


@router.get("/ml/station-insight/{station_id}")
def ml_station_insight(station_id: str):
    """Full location-specific forecast, 7-day multi-model comparison, and regional accuracy."""
    try:
        return ai_su_ml.station_insight(station_id)
    except Exception as exc:
        return _error(exc)


@router.get("/ml/point")
def ml_point_forecast(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
):
    """Nearest-station AI-SU ML weather forecast for any latitude/longitude coordinate."""
    try:
        return ai_su_ml.point_forecast(lat, lon)
    except Exception as exc:
        return _error(exc)


@router.get("/ml/alerts")
def ml_alerts(
    min_prob: float = Query(default=0.25, ge=0.0, le=1.0),
    hazard: str | None = Query(default=None),
    region: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
):
    """Active calibrated weather hazard alerts across Kazakhstan (frost, rain/snow, blizzard, icing, heat, gale)."""
    return ai_su_ml.active_alerts(
        min_prob=min_prob,
        hazard=hazard,
        region=region,
        limit=limit,
    )


@router.get("/ml/reconciliation-status")
def ml_reconciliation_status():
    """Return latest audit of official NWP/METAR drift & trend reconciliation."""
    import json

    audit_path = ai_su_ml.ML_STORE_DIR / "official_reconciliation_audit.json"
    if not audit_path.is_file():
        return {"status": "NOT_RUN", "message": "Official weather reconciliation has not been executed yet."}
    data = json.loads(audit_path.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if k != "station_audits"}


@router.post("/ml/reconcile-official")
def ml_reconcile_official(
    level_threshold_c: float = Query(default=1.5, ge=0.5, le=10.0),
    trend_threshold_c: float = Query(default=2.0, ge=0.5, le=10.0),
):
    """Parse official ECMWF/GFS/ICON forecasts + WMO METAR observations and nudge diverging ML forecasts."""
    from .official_reconciler import reconcile_forecast_store

    try:
        summary = reconcile_forecast_store(
            ai_su_ml.ML_STORE_DIR,
            level_threshold_c=level_threshold_c,
            trend_threshold_c=trend_threshold_c,
        )
        return {k: v for k, v in summary.items() if k != "station_audits"}
    except Exception as exc:
        return _error(exc)
