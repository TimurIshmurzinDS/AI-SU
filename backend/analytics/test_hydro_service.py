from pathlib import Path

import pytest

from backend.analytics import hydro_service


ROOT = Path(__file__).resolve().parents[2]


def feature(
    reference_id,
    coordinates,
    *,
    basin="IRTYSH",
    canonical_entity_ids=None,
    feature_type="RIVER_REACH",
):
    return {
        "reference_feature_id": reference_id,
        "source_feature_id": reference_id.removeprefix("reach-"),
        "feature_type": feature_type,
        "feature_name": f"River {reference_id}",
        "geometry_json": {"type": "LineString", "coordinates": coordinates},
        "geometry_crs": "EPSG:4326",
        "basin_ids": [basin],
        "canonical_entity_ids": list(canonical_entity_ids or []),
        "source_asset_id": "asset-hydrorivers",
        "source_checksum": "a" * 64,
        "source_version": "v1.0",
        "identity_status": "RESOLVED" if canonical_entity_ids else "UNRESOLVED",
    }


def test_map_catalog_exposes_stable_layer_semantics_and_bounds():
    catalog = hydro_service.map_catalog()

    assert catalog["country_code"] == "KZ"
    assert catalog["bounds"] == [46.0, 40.0, 88.0, 56.0]
    assert {layer["id"] for layer in catalog["layers"]} >= {
        "river_reaches", "water_basins", "hydro_entities", "observations"
    }
    assert all(layer["geometry_semantics"] for layer in catalog["layers"])


def test_map_features_filters_bbox_category_basin_and_limit(monkeypatch):
    rows = [
        feature("reach-100", [[70, 50], [71, 50]], basin="ISHIM"),
        feature("reach-200", [[80, 50], [81, 50]], basin="IRTYSH"),
        feature("reach-300", [[82, 50], [83, 50]], basin="IRTYSH"),
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    result = hydro_service.map_features(
        bbox=(79, 49, 84, 51),
        zoom=7,
        categories={"river_reach"},
        basin_id="IRTYSH",
        region_id=None,
        limit=1,
    )

    assert result["count"] == 1
    assert result["truncated"] is True
    assert result["features"][0]["id"] == "reach-200"
    assert result["features"][0]["properties"]["geometry_semantics"] == "REFERENCE_FEATURE"
    assert result["metadata"]["query"]["bbox"] == [79.0, 49.0, 84.0, 51.0]


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"bbox": (80, 50, 79, 51)}, "bbox"),
        ({"bbox": (0, 0, 1, 1)}, "Kazakhstan"),
        ({"limit": 5001}, "limit"),
        ({"zoom": 2}, "zoom"),
    ],
)
def test_map_features_rejects_unbounded_or_invalid_queries(kwargs, message):
    defaults = {
        "bbox": (79, 49, 84, 51),
        "zoom": 7,
        "categories": None,
        "basin_id": None,
        "region_id": None,
        "limit": 100,
    }
    with pytest.raises(ValueError, match=message):
        hydro_service.map_features(**{**defaults, **kwargs})


def test_river_at_point_uses_exact_metric_distance_and_deterministic_tie(monkeypatch):
    rows = [
        feature("reach-b", [[80.0, 49.99], [81.0, 49.99]], canonical_entity_ids=["river-b"]),
        feature("reach-a", [[80.0, 50.01], [81.0, 50.01]], canonical_entity_ids=["river-a"]),
    ]
    monkeypatch.setattr(hydro_service, "_reference_feature_rows", lambda: rows)

    selected = hydro_service.river_at_point(50.0, 80.5, max_distance_m=2000)

    assert selected["reference_feature_id"] == "reach-a"
    assert selected["canonical_entity_id"] == "river-a"
    assert selected["distance_m"] == pytest.approx(1112, rel=0.03)
    assert selected["tie_break"]["rule"] == "DISTANCE_THEN_STABLE_REFERENCE_ID"
    assert selected["tie_break"]["candidate_count"] == 2


def test_river_at_point_returns_explicit_unresolved_identity_blocker(monkeypatch):
    monkeypatch.setattr(
        hydro_service,
        "_reference_feature_rows",
        lambda: [feature("reach-100", [[80, 50], [81, 50]])],
    )

    selected = hydro_service.river_at_point(50.0, 80.5, max_distance_m=100)

    assert selected["reference_feature_id"] == "reach-100"
    assert selected["canonical_entity_id"] is None
    assert selected["blockers"] == ["CANONICAL_RIVER_IDENTITY_UNRESOLVED"]


def test_river_at_point_rejects_outside_kazakhstan_coordinates():
    with pytest.raises(ValueError, match="outside Kazakhstan"):
        hydro_service.river_at_point(35.0, 10.0)


def test_indirect_gauge_observation_is_not_presented_as_river_wide(monkeypatch):
    def query(sql, _params):
        if "fact_observation" in sql:
            return [{
                "canonical_fact_id": "obs-1",
                "station_entity_id": "station-1",
                "station_name": "Gauge 1",
                "parameter_name": "water_level",
                "observation_date": "2026-10-20",
                "value_numeric": 321.0,
                "value_text": None,
                "unit": "cm",
                "relation": "MONITORS",
                "relation_evidence_type": "DIRECT",
            }]
        return []

    monkeypatch.setattr(hydro_service, "_query_all", query)

    result = hydro_service.hydro_entity_observations("river-1")

    assert result["observations"][0]["measurement_scope"] == "STATION_OBSERVATION"
    assert result["observations"][0]["applies_to_entire_river"] is False
    assert result["observations"][0]["station_relation"] == "MONITORS"
    assert result["metadata"]["association"] == "INDIRECT_GAUGE_RELATION"


def test_profile_returns_degraded_metadata_when_dwh_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        hydro_service,
        "_query_all",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("DWH offline")),
    )

    result = hydro_service.hydro_entity_profile("river-1")

    assert result["status"] == "DEGRADED"
    assert result["blockers"] == ["DWH_UNAVAILABLE"]
    assert "offline" not in str(result).lower()


def test_observations_return_degraded_metadata_when_dwh_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        hydro_service,
        "_query_all",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("private DSN")),
    )

    result = hydro_service.hydro_entity_observations("river-1")

    assert result["status"] == "DEGRADED"
    assert result["observations"] == []
    assert result["blockers"] == ["DWH_UNAVAILABLE"]
    assert "dsn" not in str(result).lower()


def test_routes_and_frontend_contract_expose_new_hydro_services():
    routes = (ROOT / "backend" / "analytics" / "routes.py").read_text(encoding="utf-8")
    frontend = (ROOT / "frontend" / "src" / "api" / "map.ts").read_text(encoding="utf-8")

    for path in (
        "/map/catalog",
        "/map/features/v2",
        "/map/river-at-point",
        "/hydro/entities/{entity_id}/profile",
        "/hydro/entities/{entity_id}/network",
        "/hydro/entities/{entity_id}/observations",
    ):
        assert path in routes
    for contract in (
        "HydroMapCatalog",
        "HydroMapFeatureCollection",
        "RiverAtPointResponse",
        "hydroEntityProfile",
        "hydroEntityNetwork",
        "hydroEntityObservations",
    ):
        assert contract in frontend
