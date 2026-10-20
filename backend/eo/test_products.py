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


def test_catalogue_filters_entity_bbox_and_time_without_processing(monkeypatch):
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


def test_same_artifact_has_stable_product_id(monkeypatch):
    monkeypatch.setattr(products, "_product_rows", lambda: [row()])

    first = products.satellite_product_catalog()["items"][0]
    second = products.satellite_product_catalog()["items"][0]

    assert first["product_id"] == second["product_id"]
    assert products.satellite_product(first["product_id"])["artifact"]["artifact_id"] == "eo-artifact-1"


def test_product_routes_and_additive_view_are_present():
    root = Path(__file__).resolve().parents[2]
    routes = (root / "backend" / "eo" / "routes.py").read_text(encoding="utf-8")
    schema = (root / "AI-For-Energy-parser" / "src" / "dwh" / "schema.py").read_text(encoding="utf-8")

    assert '@router.get("/products")' in routes
    assert '@router.get("/products/{product_id}")' in routes
    assert "vw_satellite_products" in schema
