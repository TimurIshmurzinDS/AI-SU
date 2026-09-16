"""Public, read-only GIS routes for QGIS and the local basin outline."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Request, Response

from . import qgis_service
from .basin_boundary import basin_boundary_feature_collection


router = APIRouter(prefix="/api/gis/qgis", tags=["GIS / QGIS"])


@router.get("/basin-boundary")
def basin_boundary() -> dict:
    """Display-only basin outline; independent of QGIS WMS availability."""
    try:
        return basin_boundary_feature_collection()
    except (OSError, ValueError):
        raise HTTPException(status_code=503, detail="Basin boundary is unavailable.") from None


@router.get("/status")
async def status() -> dict[str, object]:
    return await qgis_service.qgis_status()


@router.get("/wms", response_class=Response)
async def wms(request: Request) -> Response:
    try:
        query = qgis_service.validate_wms_query(
            request.query_params.multi_items(),
            raw_query_length=len(request.scope.get("query_string", b"")),
        )
        upstream = await qgis_service.proxy_wms(query)
    except qgis_service.WmsRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except qgis_service.QgisConfigurationError:
        raise HTTPException(
            status_code=503,
            detail="QGIS gateway is not configured correctly.",
        ) from None
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="QGIS Server did not respond in time.",
        ) from None
    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="QGIS Server is unreachable.",
        ) from None

    headers = {}
    if upstream.content_type:
        headers["Content-Type"] = upstream.content_type

    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=headers,
    )
