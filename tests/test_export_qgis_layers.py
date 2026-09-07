from __future__ import annotations

import json

from scripts import export_qgis_layers


def test_export_writes_six_valid_collections_and_filters_properties(tmp_path):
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
        ]
    }

    counts = export_qgis_layers.export_layers(
        output_dir=tmp_path,
        feature_provider=lambda **_: payload,
    )

    assert set(counts) == set(export_qgis_layers.CATEGORIES)
    assert counts["hpp"] == 1
    assert counts["station"] == 0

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
