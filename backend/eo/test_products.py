from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.eo import products


def row(
    artifact_id="eo-artifact-1",
    *,
    entity_id="ent_reservoir",
    acquired="2026-05-10T08:00:00Z",
    quality="USABLE",
    science="VALIDATED_INDEPENDENT_REFERENCE",
    extent=None,
    entity_exists=True,
):
    return {
        "derived_artifact_id": artifact_id,
        "artifact_type": "WATER_MASK_COG",
        "artifact_storage_uri": f"derived/{artifact_id}.tif",
        "artifact_checksum_sha256": "a" * 64,
        "artifact_provenance": {"algorithm": "NDWI"},
        "processing_run_id": "run-1",
        "method_version": "ndwi-b03-b08-v3",
        "parameters_hash": "b" * 64,
        "quality_status": quality,
        "blocker_code": None,
        "run_provenance": {"profile": "water-mask-v3"},
        "canonical_entity_id": f"https://aiforenergy.kz/id/entity/{entity_id}",
        "entity_id": entity_id if entity_exists else None,
        "canonical_name": "Kapshagay reservoir" if entity_exists else None,
        "entity_status": "ACTIVE" if entity_exists else None,
        "aoi_spatial_id": "aoi-1",
        "aoi_checksum": "c" * 64,
        "scene_id": "scene-1",
        "provider": "copernicus",
        "collection": "sentinel-2-l2a",
        "acquisition_datetime": acquired,
        "spatial_extent": extent or {"type": "Polygon", "coordinates": [[[70, 44], [72, 44], [72, 46], [70, 46], [70, 44]]]},
        "cloud_cover_scene_percent": 12.5,
        "source_asset_id": "source-scene-1",
        "source_url": "https://catalogue.dataspace.copernicus.eu/scene-1",
        "observation_id": "observation-1",
        "metric": "surface_water_area",
        "value": 123.4,
        "unit": "km2",
        "measurement_scope": "ANALYSIS_ZONE_SURFACE_AREA",
        "scene_coverage_fraction": 0.98,
        "valid_coverage_fraction": 0.91,
        "scientific_validation_status": science,
        "definition": "Surface water area within the validated analysis zone",
        "denominator": "valid pixels in analysis zone",
    }


def test_catalogue_defaults_to_usable_products_and_separates_roles(monkeypatch):
    monkeypatch.setattr(products, "_active_fire_product", lambda: None)
    monkeypatch.setattr(products, "_product_rows", lambda: [row(), row("eo-bad", quality="UNUSABLE")])

    result = products.satellite_product_catalog()

    assert result["total"] == 1
    product = result["items"][0]
    assert product["product_id"].startswith("sat_")
    assert product["roles"]["scene_footprint"]["role"] == "SCENE_FOOTPRINT"
    assert product["roles"]["analysis_zone"]["role"] == "BOUNDED_ANALYSIS_ZONE"
    assert product["roles"]["water_mask"]["role"] == "DERIVED_WATER_MASK"
    assert product["roles"]["surface_area_observation"]["quantity"] == "SURFACE_AREA_NOT_VOLUME"
    assert "volume" not in product["display_name"].lower()
    assert product["quality"] == {
        "processing": "USABLE",
        "scientific_validation": "VALIDATED_INDEPENDENT_REFERENCE",
        "scene_cloud_percent": 12.5,
        "scene_coverage_fraction": 0.98,
        "valid_pixel_fraction": 0.91,
    }
    availability = {item["layer_id"]: item for item in result["layer_availability"]}
    assert availability["satellite_water_extent"]["state"] == "AVAILABLE"
    assert availability["satellite_water_extent"]["latest_acquisition_datetime"] == "2026-05-10T08:00:00Z"
    assert availability["active_fire_observations"]["state"] == "BLOCKED"
    assert availability["active_fire_observations"]["blockers"] == ["ACTIVE_FIRE_ARTIFACT_NOT_PUBLISHED"]


def test_catalogue_filters_entity_bbox_and_time_without_processing(monkeypatch):
    monkeypatch.setattr(products, "_active_fire_product", lambda: None)
    calls = 0

    def rows():
        nonlocal calls
        calls += 1
        return [
            row("eo-one", entity_id="ent_one", acquired="2026-05-10T08:00:00Z"),
            row("eo-two", entity_id="ent_two", acquired="2026-07-10T08:00:00Z", extent={"bbox": [80, 50, 82, 52]}),
        ]

    monkeypatch.setattr(products, "_product_rows", rows)
    result = products.satellite_product_catalog(
        entity_id="ent_two", bbox=(79, 49, 83, 53), start="2026-07-01", end="2026-07-31"
    )

    assert calls == 1
    assert [item["entity"]["entity_id"] for item in result["items"]] == ["ent_two"]


def test_orphan_and_unvalidated_products_have_explicit_blockers(monkeypatch):
    monkeypatch.setattr(products, "_active_fire_product", lambda: None)
    monkeypatch.setattr(
        products,
        "_product_rows",
        lambda: [row(entity_exists=False, science="COMPUTED_UNVALIDATED")],
    )

    product = products.satellite_product_catalog()["items"][0]

    assert product["enabled_by_default"] is False
    assert product["blockers"] == [
        "CANONICAL_ENTITY_ORPHANED",
        "SCIENTIFIC_VALIDATION_INCOMPLETE",
    ]


def test_usable_unvalidated_water_product_is_preliminary_not_missing(monkeypatch):
    monkeypatch.setattr(products, "_active_fire_product", lambda: None)
    monkeypatch.setattr(
        products,
        "_product_rows",
        lambda: [row(science="COMPUTED_UNVALIDATED")],
    )

    availability = {
        item["layer_id"]: item
        for item in products.satellite_product_catalog()["layer_availability"]
    }["satellite_water_extent"]

    assert availability["state"] == "PRELIMINARY"
    assert availability["product_count"] == 1
    assert availability["blockers"] == ["SCIENTIFIC_VALIDATION_INCOMPLETE"]


def test_same_artifact_has_stable_product_id(monkeypatch):
    monkeypatch.setattr(products, "_active_fire_product", lambda: None)
    monkeypatch.setattr(products, "_product_rows", lambda: [row()])

    first = products.satellite_product_catalog()["items"][0]
    second = products.satellite_product_catalog()["items"][0]

    assert first["product_id"] == second["product_id"]
    assert products.satellite_product(first["product_id"])["artifact"]["artifact_id"] == "eo-artifact-1"


def test_catalogue_collapses_observation_metrics_into_one_product_per_artifact(monkeypatch):
    area = row()
    area.update({"metric": "water_area_valid_aoi_km2", "value": 137.4, "unit": "km2"})
    fraction = row()
    fraction.update({"metric": "water_fraction_valid", "value": 0.68, "unit": "1"})
    monkeypatch.setattr(products, "_active_fire_product", lambda: None)
    monkeypatch.setattr(products, "_product_rows", lambda: [fraction, area])

    result = products.satellite_product_catalog()

    assert result["total"] == 1
    observation = result["items"][0]["roles"]["surface_area_observation"]
    assert observation["metric"] == "water_area_valid_aoi_km2"
    assert observation["value"] == 137.4


def test_product_rows_fall_back_to_base_tables_when_projection_view_is_missing(monkeypatch):
    from sqlalchemy.exc import ProgrammingError

    expected = row()

    class Result:
        def mappings(self):
            return iter([expected])

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, statement):
            sql = str(statement)
            if "vw_satellite_products" in sql:
                raise ProgrammingError(sql, {}, Exception('relation "vw_satellite_products" does not exist'))
            if "eo_derived_artifact" in sql:
                return Result()
            raise AssertionError(f"unexpected query: {sql}")

    class Database:
        def connect(self):
            return Connection()

        def dispose(self):
            return None

    monkeypatch.setattr(products, "engine", Database)

    assert products._product_rows() == [expected]


def test_real_local_active_fire_geojson_is_exposed_as_observation_product(monkeypatch, tmp_path):
    payload = {
        "type": "FeatureCollection",
        "properties": {
            "provider": "NASA FIRMS",
            "collection": "VIIRS_NOAA20_NRT",
            "acquisition_datetime": "2026-10-20T07:15:00Z",
            "source_url": "https://firms.modaps.eosdis.nasa.gov/",
        },
        "features": [{
            "type": "Feature",
            "properties": {"confidence": "nominal", "observed_at": "2026-10-20T07:15:00Z"},
            "geometry": {"type": "Point", "coordinates": [76.9, 43.2]},
        }],
    }
    artifact = tmp_path / "active-fires.geojson"
    artifact.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setenv("ACTIVE_FIRE_GEOJSON_PATH", str(artifact))
    monkeypatch.setattr(products, "_product_rows", lambda: [])

    result = products.satellite_product_catalog()

    assert result["total"] == 1
    product = result["items"][0]
    assert product["product_type"] == "SATELLITE_ACTIVE_FIRE"
    assert product["roles"]["active_fire_observations"]["href"] == "/api/eo/observations/active-fires"
    assert product["quality"]["processing"] == "USABLE"
    assert product["provenance"]["provider"] == "NASA FIRMS"
    availability = {item["layer_id"]: item for item in result["layer_availability"]}
    assert availability["active_fire_observations"]["state"] == "AVAILABLE"
    assert availability["active_fire_observations"]["product_count"] == 1


def test_active_fire_artifact_requires_explicit_provenance(monkeypatch, tmp_path):
    artifact = tmp_path / "active-fires.geojson"
    artifact.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
    monkeypatch.setenv("ACTIVE_FIRE_GEOJSON_PATH", str(artifact))
    monkeypatch.setattr(products, "_product_rows", lambda: [])

    result = products.satellite_product_catalog()

    assert result["items"] == []
    availability = {item["layer_id"]: item for item in result["layer_availability"]}
    assert availability["active_fire_observations"]["blockers"] == ["ACTIVE_FIRE_ARTIFACT_PROVENANCE_INVALID"]


def test_active_fire_artifact_rejects_observations_outside_kazakhstan(monkeypatch, tmp_path):
    payload = {
        "type": "FeatureCollection",
        "properties": {"provider": "provider", "collection": "collection",
                       "acquisition_datetime": "2026-10-20T07:15:00Z", "source_url": "https://example.test"},
        "features": [{"type": "Feature", "properties": {},
                      "geometry": {"type": "Point", "coordinates": [10, 10]}}],
    }
    artifact = tmp_path / "active-fires.geojson"
    artifact.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setenv("ACTIVE_FIRE_GEOJSON_PATH", str(artifact))
    monkeypatch.setattr(products, "_product_rows", lambda: [])

    availability = {item["layer_id"]: item for item in products.satellite_product_catalog()["layer_availability"]}

    assert availability["active_fire_observations"]["blockers"] == ["ACTIVE_FIRE_ARTIFACT_OUTSIDE_KAZAKHSTAN"]


def test_product_routes_and_additive_view_are_present():
    root = Path(__file__).resolve().parents[2]
    routes = (root / "backend" / "eo" / "routes.py").read_text(encoding="utf-8")
    schema = (root / "AI-For-Energy-parser" / "src" / "dwh" / "schema.py").read_text(encoding="utf-8")

    assert '@router.get("/products")' in routes
    assert '@router.get("/products/{product_id}")' in routes
    assert "vw_satellite_products" in schema
