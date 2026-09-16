from __future__ import annotations

import asyncio

import httpx
from fastapi import FastAPI

from backend.gis.basin_boundary import basin_boundary_feature_collection
from backend.gis.routes import router


def test_basin_boundary_uses_local_shapefile_geometry_only():
    payload = basin_boundary_feature_collection()
    assert payload["type"] == "FeatureCollection"
    feature = payload["features"][0]
    # The 13 overlapping source polygons must yield only the outer perimeter.
    assert feature["geometry"]["type"] == "Polygon"
    assert feature["properties"] == {
        "label": "Иле–Балхашский бассейн",
        "source": "mapshape/basin_data.shp",
        "source_crs": "EPSG:3857",
    }
    points = [point for ring in feature["geometry"]["coordinates"] for point in ring]
    assert points
    assert all(72 < lon < 84 and 42 < lat < 50 for lon, lat in points)


def test_boundary_route_is_available_without_qgis_server():
    app = FastAPI()
    app.include_router(router)

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://local.test") as client:
            return await client.get("/api/gis/qgis/basin-boundary")

    response = asyncio.run(exercise())
    assert response.status_code == 200
    assert response.json()["features"][0]["id"] == "ile-balkhash-basin-boundary"
