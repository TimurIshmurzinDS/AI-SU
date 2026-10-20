from __future__ import annotations

import json
from pathlib import Path

from shapely.geometry import shape


ROOT = Path(__file__).resolve().parents[1]
PUBLICATION = ROOT / "backend" / "resources" / "kazakhstan-national-hydropower.geojson"
MANIFEST = ROOT / "backend" / "resources" / "kazakhstan-national-hydropower.manifest.json"


def test_checked_in_national_hydropower_publication_is_traceable_and_mappable():
    payload = json.loads(PUBLICATION.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    assert payload["type"] == "FeatureCollection"
    assert payload["metadata"]["country_code"] == "KZ"
    assert payload["metadata"]["review_status"] == "SOURCE_PUBLISHED"
    assert payload["metadata"]["feature_count"] >= 40
    assert payload["metadata"]["basin_boundary_count"] == 8
    assert payload["metadata"]["basin_count"] >= 5
    assert manifest["source_record_count"] >= payload["metadata"]["feature_count"]
    assert manifest["unresolved_record_count"] > 0
    assert all(item.get("reason") for item in manifest["unresolved_records"])

    source_names = set()
    basin_ids = set()
    for feature in payload["features"]:
        point = shape(feature["geometry"])
        assert point.geom_type == "Point"
        assert 39 <= point.y <= 56.5
        assert 45 <= point.x <= 88.5
        properties = feature["properties"]
        assert properties["source_record_id"]
        assert properties["source_checksum"]
        assert properties["coordinate_quality"]
        source_names.add(properties["source_name"])
        if properties.get("basin_id"):
            basin_ids.add(properties["basin_id"])

    assert source_names == {
        "Kazakhstan renewable-energy hydropower registry",
        "Global Energy Monitor Global Hydropower Tracker",
    }
    assert len(basin_ids) == payload["metadata"]["basin_count"]
