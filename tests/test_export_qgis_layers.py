from __future__ import annotations

import json

from scripts import export_qgis_layers


def test_export_writes_point_and_network_collections_and_filters_properties(tmp_path):
    payload = {
        "features": [
            {
                "id": "dwh:plants:7",
                "label": "Bukhtarma",
                "type": "Hydropower",
                "category": "hpp",
                "category_label": "HPP",
                "lat": 49.2,
                "lon": 83.5,
                "source": "PostgreSQL DWH",
                "source_kind": "dwh",
                "dataset": "plants",
                "dataset_label": "Plants",
                "properties": [
                    {"key": "capacity_mw", "value": 675},
                    {"key": "password", "value": "must-not-leak"},
                    {"key": "owner", "value": {"nested": "unsafe"}},
                ],
            },
            {
                "id": "bad-coordinate",
                "category": "station",
                "lat": 95,
                "lon": 70,
            },
        ],
        "network_links": [{
            "id": "network:1",
            "source_iri": "https://example.test/hpp",
            "target_iri": "https://example.test/substation",
            "source_label": "HPP",
            "target_label": "Substation",
            "predicate": "feeds",
            "source_lat": 43.5,
            "source_lon": 77.1,
            "target_lat": 43.7,
            "target_lon": 77.4,
            "provenance": "GraphDB asserted semantic relation",
            "geometry_semantics": "SEMANTIC_RELATION",
            "not_physical_infrastructure": True,
        }],
    }

    counts = export_qgis_layers.export_layers(
        output_dir=tmp_path,
        feature_provider=lambda **_: payload,
    )

    assert set(counts) == {
        *export_qgis_layers.CATEGORIES,
        export_qgis_layers.NETWORK_LAYER,
    }
    assert counts["hpp"] == 1
    assert counts["station"] == 0
    assert counts[export_qgis_layers.NETWORK_LAYER] == 1

    for category in export_qgis_layers.CATEGORIES:
        path = tmp_path / f"{category}.geojson"
        assert path.exists()
        assert not path.read_bytes().startswith(b"\xef\xbb\xbf")
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["type"] == "FeatureCollection"
        assert isinstance(document["features"], list)

    feature = json.loads((tmp_path / "hpp.geojson").read_text(encoding="utf-8"))["features"][0]
    assert feature["geometry"] == {"type": "Point", "coordinates": [83.5, 49.2]}
    assert feature["properties"]["source"] == "PostgreSQL DWH"
    assert feature["properties"]["dataset"] == "plants"
    assert feature["properties"]["capacity_mw"] == 675
    assert "password" not in feature["properties"]
    assert "owner" not in feature["properties"]

    network = json.loads(
        (tmp_path / "semantic_relation_links.geojson").read_text(encoding="utf-8")
    )["features"][0]
    assert network["geometry"] == {
        "type": "LineString",
        "coordinates": [[77.1, 43.5], [77.4, 43.7]],
    }
    assert network["properties"]["predicate"] == "feeds"
    assert network["properties"]["geometry_semantics"] == "SEMANTIC_RELATION"
    assert network["properties"]["not_physical_infrastructure"] is True


def test_physical_river_line_is_not_flattened_to_representative_point(tmp_path):
    payload = {"features": [{
        "id": "spatial:river", "label": "Ili", "type": "River",
        "category": "river", "category_label": "River", "lat": 44.0, "lon": 77.0,
        "source": "Validated spatial registry", "source_kind": "spatial_registry",
        "dataset": "spatial_representations", "dataset_label": "Physical geometry",
        "geometry_role": "PHYSICAL_GEOMETRY", "geometry_type": "LineString",
        "geometry": {"type": "LineString", "coordinates": [[76.0, 44.0], [77.0, 44.5]]},
    }]}
    export_qgis_layers.export_layers(output_dir=tmp_path, feature_provider=lambda **_: payload)
    feature = json.loads((tmp_path / "river.geojson").read_text(encoding="utf-8"))["features"][0]
    assert feature["geometry"]["type"] == "LineString"


def test_unknown_category_is_published_as_other(tmp_path):
    payload = {
        "features": [
            {
                "id": "kg:1",
                "label": "Real source point",
                "type": "Entity",
                "category": "unexpected",
                "lat": 45,
                "lon": 75,
                "source": "GraphDB",
                "dataset": "semantic",
            }
        ]
    }

    counts = export_qgis_layers.export_layers(
        output_dir=tmp_path,
        feature_provider=lambda **_: payload,
    )

    assert counts["other"] == 1
    document = json.loads((tmp_path / "other.geojson").read_text(encoding="utf-8"))
    assert document["features"][0]["properties"]["category"] == "other"


def test_reference_hydrography_is_exported_as_distinct_qgis_layers(tmp_path):
    reference = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "id": "reference-hydrography-river_reach",
            "geometry": {
                "type": "MultiLineString",
                "coordinates": [[[76.0, 44.0], [77.0, 44.2]]],
            },
            "properties": {
                "feature_type": "river_reach",
                "layer_semantics": "REFERENCE_HYDROGRAPHY_NOT_CANONICAL",
            },
        }],
        "metadata": {"counts": {"river_reach": 14954}},
    }

    counts = export_qgis_layers.export_layers(
        output_dir=tmp_path,
        feature_provider=lambda **_: {"features": [], "network_links": []},
        reference_provider=lambda: reference,
    )

    assert counts["reference_rivers"] == 14954
    rivers = json.loads(
        (tmp_path / "reference_rivers.geojson").read_text(encoding="utf-8")
    )
    assert rivers["features"][0]["geometry"]["type"] == "MultiLineString"
    assert json.loads(
        (tmp_path / "reference_lakes.geojson").read_text(encoding="utf-8")
    )["features"] == []
