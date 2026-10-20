from __future__ import annotations

from backend.analytics import map_service
import json
import pytest
from pathlib import Path


@pytest.fixture(autouse=True)
def _empty_national_publication(monkeypatch):
    """Keep merge-contract fixtures isolated from the checked-in catalog."""
    monkeypatch.setattr(
        map_service,
        "NATIONAL_HYDROPOWER_PUBLICATION",
        Path(".test-tmp/missing-national-hydropower.geojson"),
    )


def test_station_type_wins_when_label_mentions_hpp():
    assert map_service._category(
        "Иле - выше Капшагайской ГЭС", "HydrologicalStation", "graphdb"
    ) == ("station", "Гидропост")


def test_spatial_station_type_wins_when_label_mentions_hpp():
    assert map_service._category(
        "Иле - выше Капшагайской ГЭС", "station", "spatial_registry"
    ) == ("station", "Гидропост")


def test_graph_map_point_exposes_canonical_identity_without_db_or_network(monkeypatch):
    iri = "https://aiforenergy.kz/id/entity/ent_fixture_reservoir"
    monkeypatch.setattr(map_service, "service_sparql", lambda _query: [{
        "s": iri, "label": "Fixture Reservoir",
        "type": "https://aiforenergy.kz/ontology/Reservoir",
        "lat": "43.1", "lon": "78.9",
    }])
    feature = map_service.graph_map_features(limit=1)[0]
    assert feature["id"] == f"kg:{iri}"
    assert feature["iri"] == iri
    assert feature["canonical_entity_id"] == "ent_fixture_reservoir"
    assert feature["type"] == "Reservoir"
    assert feature["source_kind"] == "graphdb"
    assert feature["geometry_type"] == "Point"


def test_spatial_registry_feature_is_selectable_before_graph_projection(tmp_path, monkeypatch):
    entity_id = "ent_fixture_river"
    entities = tmp_path / "entities.jsonl"
    entities.write_text(json.dumps({
        "entity_id": entity_id, "entity_type": "river",
        "canonical_name": "Fixture River", "aliases": ["Fixture"],
    }) + "\n", encoding="utf-8")
    spatial = tmp_path / "spatial"
    spatial.mkdir()
    (spatial / "spatial-fixture.json").write_text(json.dumps({
        "spatial_id": "spatial-fixture", "validation_status": "VALIDATED",
        "geometry_role": "PHYSICAL_GEOMETRY", "entity_type": "river",
        "canonical_entity_iri": f"https://aiforenergy.kz/id/entity/{entity_id}",
        "geometry_type": "LineString",
        "geometry": {"type": "LineString", "coordinates": [[77, 43], [78, 44]]},
        "source_dataset": "Named rivers", "source_feature_id": "way/1",
    }), encoding="utf-8")
    monkeypatch.setattr(map_service, "ENTITY_REGISTRY", entities)
    monkeypatch.setattr(map_service, "SPATIAL_STORE", spatial)
    feature = map_service.spatial_map_features()[0]
    assert feature["iri"].endswith(entity_id)
    assert feature["category"] == "river"
    assert feature["source_kind"] == "spatial_registry"
    assert feature["geometry_type"] == "LineString"


def test_reference_only_spatial_identity_is_not_published_on_application_map(
    tmp_path, monkeypatch
):
    entity_id = "ent_reference_only_river"
    entities = tmp_path / "entities.jsonl"
    entities.write_text(json.dumps({
        "entity_id": entity_id, "entity_type": "river",
        "canonical_name": "Reference River", "aliases": [],
        "metadata": {"reference_layer_only": True, "scope_status": "OUT_OF_SCOPE"},
    }) + "\n", encoding="utf-8")
    spatial = tmp_path / "spatial"
    spatial.mkdir()
    (spatial / "spatial-reference.json").write_text(json.dumps({
        "spatial_id": "spatial-reference", "validation_status": "VALIDATED",
        "geometry_role": "PHYSICAL_GEOMETRY", "entity_type": "river",
        "canonical_entity_iri": f"https://aiforenergy.kz/id/entity/{entity_id}",
        "geometry_type": "LineString",
        "geometry": {"type": "LineString", "coordinates": [[77, 43], [78, 44]]},
        "source_dataset": "Reference rivers", "source_feature_id": "way/2",
    }), encoding="utf-8")
    monkeypatch.setattr(map_service, "ENTITY_REGISTRY", entities)
    monkeypatch.setattr(map_service, "SPATIAL_STORE", spatial)

    assert map_service.spatial_map_features() == []


def test_map_merges_graph_alias_duplicate_into_selectable_spatial_identity(
    tmp_path, monkeypatch
):
    graph_id = "ent_graph_kapshagay"
    spatial_id = "ent_spatial_kapshagay"
    entities = tmp_path / "entities.jsonl"
    entities.write_text("\n".join([
        json.dumps({
            "entity_id": graph_id,
            "canonical_name": "Kapshagayskoye Vodokhranilishche",
            "aliases": ["Kapchagay Reservoir"],
        }),
        json.dumps({
            "entity_id": spatial_id,
            "canonical_name": "Капшагайское водохранилище",
            "aliases": ["Kapchagay Reservoir"],
        }),
    ]) + "\n", encoding="utf-8")
    graph_feature = {
        "id": "kg:fixture", "iri": f"https://aiforenergy.kz/id/entity/{graph_id}",
        "label": "Kapshagayskoye Vodokhranilishche", "category": "reservoir",
        "lat": 43.80759, "lon": 77.53231, "source_kind": "graphdb",
        "properties": [{"key": "iri", "label": "IRI", "value": "kg:fixture"}],
    }
    spatial_feature = {
        "id": f"spatial:{spatial_id}",
        "iri": f"https://aiforenergy.kz/id/entity/{spatial_id}",
        "canonical_entity_id": spatial_id, "label": "Капшагайское водохранилище",
        "aliases": ["Kapchagay Reservoir"], "category": "reservoir",
        "lat": 43.82866, "lon": 77.60879, "source_kind": "spatial_registry",
        "geometry_type": "Polygon", "properties": [
            {"key": "spatial_id", "label": "Spatial ID", "value": "spatial-fixture"}
        ],
    }
    graph_feature["canonical_entity_id"] = graph_id
    monkeypatch.setattr(map_service, "ENTITY_REGISTRY", entities)
    monkeypatch.setattr(map_service, "dwh_map_features", lambda _limit: [])
    monkeypatch.setattr(map_service, "graph_map_features", lambda _limit: [graph_feature])
    monkeypatch.setattr(map_service, "spatial_map_features", lambda _limit: [spatial_feature])
    monkeypatch.setattr(map_service, "graph_network_links", lambda: [])

    result = map_service.map_features()

    assert result["count"] == 1
    feature = result["features"][0]
    assert feature["id"] == f"spatial:{spatial_id}"
    assert feature["geometry_type"] == "Polygon"
    assert feature["linked_graph_iri"] == graph_feature["iri"]
    assert {item["key"] for item in feature["properties"]} >= {
        "spatial_id", "iri", "linked_graph_iri",
    }


def test_map_prefers_physical_geometry_when_graph_uses_same_canonical_id(monkeypatch):
    iri = "https://aiforenergy.kz/id/entity/ent_same"
    graph = {
        "id": "kg:same", "iri": iri, "canonical_entity_id": "ent_same",
        "label": "Reservoir", "category": "reservoir", "lat": 43.1, "lon": 77.1,
        "source_kind": "graphdb", "properties": [],
    }
    spatial = {
        "id": "spatial:ent_same", "iri": iri, "canonical_entity_id": "ent_same",
        "label": "Reservoir", "category": "reservoir", "lat": 43.2, "lon": 77.2,
        "source_kind": "spatial_registry", "geometry_type": "Polygon", "properties": [],
    }
    monkeypatch.setattr(map_service, "dwh_map_features", lambda _limit: [])
    monkeypatch.setattr(map_service, "graph_map_features", lambda _limit: [graph])
    monkeypatch.setattr(map_service, "spatial_map_features", lambda _limit: [spatial])
    monkeypatch.setattr(map_service, "graph_network_links", lambda: [])
    monkeypatch.setattr(map_service, "_canonical_entities", lambda: {})

    feature = map_service.map_features()["features"][0]

    assert feature["id"] == "spatial:ent_same"
    assert feature["geometry_type"] == "Polygon"
    assert feature["linked_graph_iri"] == iri


def test_map_uses_one_canonical_graph_identity_for_same_dwh_object(monkeypatch):
    iri = "https://aiforenergy.kz/id/entity/ent_hpp"
    common = {
        "label": "Fixture HPP", "category": "hpp", "lat": 43.1, "lon": 77.1,
        "geometry_type": "Point",
    }
    dwh = {
        **common, "id": "dwh:hpp:1", "source_kind": "dwh", "dataset": "hpp_view",
        "properties": [{"key": "capacity_mw", "label": "Capacity", "value": 100}],
    }
    graph = {
        **common, "id": "kg:hpp", "iri": iri, "canonical_entity_id": "ent_hpp",
        "source_kind": "graphdb", "properties": [
            {"key": "iri", "label": "IRI", "value": iri}
        ],
    }
    monkeypatch.setattr(map_service, "dwh_map_features", lambda _limit: [dwh])
    monkeypatch.setattr(map_service, "graph_map_features", lambda _limit: [graph])
    monkeypatch.setattr(map_service, "spatial_map_features", lambda _limit: [])
    monkeypatch.setattr(map_service, "graph_network_links", lambda: [])
    monkeypatch.setattr(map_service, "_canonical_entities", lambda: {})

    result = map_service.map_features()

    assert result["count"] == 1
    feature = result["features"][0]
    assert feature["id"] == "kg:hpp"
    assert feature["canonical_entity_id"] == "ent_hpp"
    assert {item["key"] for item in feature["properties"]} == {"iri", "capacity_mw"}


def test_national_hydropower_publication_is_selectable_without_databases(
    tmp_path, monkeypatch
):
    publication = tmp_path / "national-hydropower.geojson"
    publication.write_text(json.dumps({
        "type": "FeatureCollection",
        "metadata": {
            "review_status": "SOURCE_PUBLISHED",
            "country_code": "KZ",
            "feature_count": 1,
        },
        "features": [{
            "type": "Feature",
            "id": "kz-hpp:fixture",
            "geometry": {"type": "Point", "coordinates": [77.1, 43.9]},
            "properties": {
                "name": "Fixture HPP",
                "source_name": "Fixture registry",
                "source_record_id": "fixture-1",
                "capacity_mw": 100,
                "basin_id": "BALKHASH_ALAKOL",
            },
        }],
    }), encoding="utf-8")
    monkeypatch.setattr(map_service, "NATIONAL_HYDROPOWER_PUBLICATION", publication)

    features = map_service.publication_map_features(10)

    assert len(features) == 1
    assert features[0]["id"] == "publication:kz-hpp:fixture"
    assert features[0]["category"] == "hpp"
    assert features[0]["source_kind"] == "publication"
    assert {item["key"] for item in features[0]["properties"]} >= {
        "capacity_mw", "basin_id", "source_record_id",
    }


def test_map_remains_available_when_dwh_and_graph_are_down(monkeypatch):
    published = {
        "id": "publication:kz-hpp:fixture", "label": "Fixture HPP",
        "type": "hydropower_plant", "category": "hpp", "category_label": "ГЭС",
        "lat": 43.9, "lon": 77.1, "source": "National publication",
        "source_kind": "publication", "geometry_type": "Point",
        "dataset": "national_hydropower", "dataset_label": "National hydropower",
        "properties": [],
    }
    monkeypatch.setattr(
        map_service, "dwh_map_features",
        lambda _limit: (_ for _ in ()).throw(RuntimeError("dwh unavailable")),
    )
    monkeypatch.setattr(
        map_service, "graph_map_features",
        lambda _limit: (_ for _ in ()).throw(RuntimeError("graph unavailable")),
    )
    monkeypatch.setattr(map_service, "publication_map_features", lambda _limit: [published])
    monkeypatch.setattr(map_service, "spatial_map_features", lambda _limit: [])
    monkeypatch.setattr(map_service, "graph_network_links", lambda _features: {
        "links": [], "inventory": [], "coverage": {}, "blockers": {},
    })

    result = map_service.map_features()

    assert result["count"] == 1
    assert result["publication_count"] == 1
    assert result["dwh_count"] == 0
    assert "dwh unavailable" in result["source_errors"]["dwh"]
    assert "graph unavailable" in result["graph_error"]
