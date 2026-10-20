from __future__ import annotations

import asyncio

import httpx
from fastapi import FastAPI
from shapely.geometry import shape

from backend.gis.basin_boundary import basin_boundary_feature_collection
from backend.gis.routes import router


def test_basin_boundary_prefers_the_national_balkhash_alakol_alias():
    payload = basin_boundary_feature_collection()
    assert payload["type"] == "FeatureCollection"
    assert payload["metadata"]["compatibility_alias"] is True
    assert payload["metadata"]["coverage"] == "ALL_EIGHT_KAZAKHSTAN_WATER_BASINS"
    feature = payload["features"][0]
    assert feature["id"] == "BALKHASH_ALAKOL"
    assert feature["properties"]["basin_id"] == "BALKHASH_ALAKOL"
    geometry = shape(feature["geometry"])
    assert geometry.geom_type in {"Polygon", "MultiPolygon"}
    assert geometry.is_valid
    assert 72 < geometry.bounds[0] < geometry.bounds[2] < 84
    assert 42 < geometry.bounds[1] < geometry.bounds[3] < 50


def test_boundary_route_is_available_without_qgis_server():
    app = FastAPI()
    app.include_router(router)

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://local.test") as client:
            return await client.get("/api/gis/qgis/basin-boundary")

    response = asyncio.run(exercise())
    assert response.status_code == 200
    assert response.json()["features"][0]["id"] == "BALKHASH_ALAKOL"
