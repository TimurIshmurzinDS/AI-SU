from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI
from shapely.geometry import box, shape

from backend.gis import administrative_boundaries, basin_boundaries
from backend.gis.routes import router


BASIN_IDS = {
    "ARAL_SYRDARYA",
    "BALKHASH_ALAKOL",
    "IRTYSH",
    "ISHIM",
    "NURA_SARYSU",
    "TOBOL_TORGAI",
    "ZHAYIK_CASPIAN",
    "SHU_TALAS",
}


def _write_basins(path, *, review_status="VALIDATED"):
    features = []
    for index, basin_id in enumerate(sorted(BASIN_IDS)):
        lon = 48 + index * 4
        features.append({
            "type": "Feature",
            "id": basin_id,
            "properties": {
                "basin_id": basin_id,
                "name": basin_id.replace("_", " ").title(),
                "aliases": [basin_id.lower()],
                "source_locator": f"appendix-{index + 1}",
            },
            "geometry": box(lon, 43, lon + 3, 48).__geo_interface__,
        })
    path.write_text(json.dumps({
        "type": "FeatureCollection",
        "metadata": {
            "source_asset_id": "asset-order-1-od",
            "source_checksum": "a" * 64,
            "source_url": "https://www.gov.kz/org/maidd/documents/details/744463",
            "source_version": "Order No. 1-OD/2024-07-23",
            "derivation_method": "OFFICIAL_TEXT_DERIVED_GEOMETRY",
            "review_status": review_status,
            "reviewers": ["reviewer-a", "reviewer-b"],
            "crs": "EPSG:4326",
        },
        "features": features,
    }), encoding="utf-8")


def _write_admin(path):
    path.write_text(json.dumps({
        "type": "FeatureCollection",
        "metadata": {
            "source_asset_id": "asset-nsdi-kz-boundaries",
            "source_checksum": "b" * 64,
            "source_url": "local-export://nsdi-kazakhstan-boundaries",
            "source_policy": "LOCAL_EXPORT_ONLY",
            "source_version": "2026-10",
            "review_status": "VALIDATED",
            "geometry_role": "OFFICIAL_ADMINISTRATIVE_BOUNDARY",
            "crs": "EPSG:4326",
        },
        "features": [
            {
                "type": "Feature",
                "id": "KZ",
                "properties": {"boundary_level": "country", "country_code": "KZ", "name": "Kazakhstan"},
                "geometry": box(46, 40, 88, 56).__geo_interface__,
            },
            {
                "type": "Feature",
                "id": "KZ-ALA",
                "properties": {"boundary_level": "region", "region_id": "KZ-ALA", "name": "Almaty Region"},
                "geometry": box(74, 42, 82, 47).__geo_interface__,
            },
            {
                "type": "Feature",
                "id": "KZ-AKM",
                "properties": {"boundary_level": "region", "region_id": "KZ-AKM", "name": "Akmola Region"},
                "geometry": box(66, 49, 76, 54).__geo_interface__,
            },
        ],
    }), encoding="utf-8")


def test_basin_publication_exposes_exact_ids_valid_wgs84_and_provenance(tmp_path, monkeypatch):
    source = tmp_path / "basins.geojson"
    _write_basins(source)
    monkeypatch.setenv("KZ_BASIN_BOUNDARIES_PATH", str(source))

    payload = basin_boundaries.basin_boundaries_feature_collection()

    assert {feature["properties"]["basin_id"] for feature in payload["features"]} == BASIN_IDS
    assert payload["metadata"]["derivation_method"] == "OFFICIAL_TEXT_DERIVED_GEOMETRY"
    assert payload["metadata"]["review_status"] == "VALIDATED"
    assert payload["metadata"]["source_checksum"] == "a" * 64
    assert all(shape(feature["geometry"]).is_valid for feature in payload["features"])
    assert all(-180 <= value <= 180 for feature in payload["features"] for value in shape(feature["geometry"]).bounds)


def test_basin_reader_cache_invalidates_on_size_or_mtime_change(tmp_path, monkeypatch):
    source = tmp_path / "basins.geojson"
    _write_basins(source)
    monkeypatch.setenv("KZ_BASIN_BOUNDARIES_PATH", str(source))
    first = basin_boundaries.basin_boundaries_feature_collection()
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["metadata"]["source_version"] = "Order No. 1-OD/2024-07-23 revised"
    source.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    second = basin_boundaries.basin_boundaries_feature_collection()

    assert first["metadata"]["source_version"] != second["metadata"]["source_version"]


def test_basin_reader_rejects_unvalidated_publication(tmp_path, monkeypatch):
    source = tmp_path / "basins.geojson"
    _write_basins(source, review_status="DRAFT")
    monkeypatch.setenv("KZ_BASIN_BOUNDARIES_PATH", str(source))

    with pytest.raises(basin_boundaries.BoundaryPublicationError, match="VALIDATED"):
        basin_boundaries.basin_boundaries_feature_collection()


def test_basin_reader_accepts_checksum_backed_source_published_geometry(tmp_path, monkeypatch):
    source = tmp_path / "basins.geojson"
    _write_basins(source)
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["metadata"].update({
        "review_status": "SOURCE_PUBLISHED",
        "derivation_method": "SOURCE_GEOJSON_NORMALIZATION",
        "coverage": "ALL_EIGHT_KAZAKHSTAN_WATER_BASINS",
        "publisher": "WaterBalance Kazakhstan",
        "reviewers": [],
    })
    source.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("KZ_BASIN_BOUNDARIES_PATH", str(source))

    result = basin_boundaries.basin_boundaries_feature_collection()

    assert result["metadata"]["review_status"] == "SOURCE_PUBLISHED"
    assert len(result["features"]) == 8


def test_admin_publication_separates_country_and_current_region_ids(tmp_path, monkeypatch):
    source = tmp_path / "admin.geojson"
    _write_admin(source)
    monkeypatch.setenv("KZ_ADMIN_BOUNDARIES_PATH", str(source))

    country = administrative_boundaries.kazakhstan_boundary_feature_collection()
    regions = administrative_boundaries.region_boundaries_feature_collection()

    assert [feature["properties"]["country_code"] for feature in country["features"]] == ["KZ"]
    assert {feature["properties"]["region_id"] for feature in regions["features"]} == {"KZ-ALA", "KZ-AKM"}
    assert shape(country["features"][0]["geometry"]).bounds == (46.0, 40.0, 88.0, 56.0)
    assert regions["metadata"]["source_policy"] == "LOCAL_EXPORT_ONLY"


def test_new_gis_routes_and_compatibility_alias(tmp_path, monkeypatch):
    basins = tmp_path / "basins.geojson"
    admin = tmp_path / "admin.geojson"
    _write_basins(basins)
    _write_admin(admin)
    monkeypatch.setenv("KZ_BASIN_BOUNDARIES_PATH", str(basins))
    monkeypatch.setenv("KZ_ADMIN_BOUNDARIES_PATH", str(admin))
    app = FastAPI()
    app.include_router(router)

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://local.test") as client:
            return [
                await client.get("/api/gis/qgis/basins"),
                await client.get("/api/gis/qgis/regions"),
                await client.get("/api/gis/qgis/kazakhstan-boundary"),
                await client.get("/api/gis/qgis/basin-boundary"),
            ]

    responses = asyncio.run(exercise())

    assert all(response.status_code == 200 for response in responses)
    assert len(responses[0].json()["features"]) == 8
    assert len(responses[1].json()["features"]) == 2
    assert responses[2].json()["features"][0]["id"] == "KZ"
    assert responses[3].json()["features"][0]["properties"]["basin_id"] == "BALKHASH_ALAKOL"


def test_missing_publication_routes_return_sanitized_503(tmp_path, monkeypatch):
    monkeypatch.setenv("KZ_BASIN_BOUNDARIES_PATH", str(tmp_path / "missing-basins.geojson"))
    monkeypatch.setenv("KZ_ADMIN_BOUNDARIES_PATH", str(tmp_path / "missing-admin.geojson"))
    app = FastAPI()
    app.include_router(router)

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://local.test") as client:
            return [
                await client.get("/api/gis/qgis/basins"),
                await client.get("/api/gis/qgis/regions"),
                await client.get("/api/gis/qgis/kazakhstan-boundary"),
            ]

    responses = asyncio.run(exercise())

    assert [response.status_code for response in responses] == [503, 503, 503]
    assert all("missing" not in str(response.json()).casefold() for response in responses)


def test_default_boundary_publications_are_container_ready(monkeypatch):
    monkeypatch.delenv("KZ_BASIN_BOUNDARIES_PATH", raising=False)
    monkeypatch.delenv("KZ_ADMIN_BOUNDARIES_PATH", raising=False)

    basins = basin_boundaries.basin_boundaries_feature_collection()
    regions = administrative_boundaries.region_boundaries_feature_collection()

    assert {feature["properties"]["basin_id"] for feature in basins["features"]} == BASIN_IDS
    assert len(regions["features"]) >= 17
    assert len({feature["properties"]["region_id"] for feature in regions["features"]}) == len(regions["features"])
