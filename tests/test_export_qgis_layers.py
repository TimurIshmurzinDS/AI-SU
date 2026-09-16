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
        (tmp_path / "energy_network_links.geojson").read_text(encoding="utf-8")
    )["features"][0]
    assert network["geometry"] == {
        "type": "LineString",
        "coordinates": [[77.1, 43.5], [77.4, 43.7]],
    }
    assert network["properties"]["predicate"] == "feeds"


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
