from __future__ import annotations

import json
from pathlib import Path

from shapely.geometry import shape


ROOT = Path(__file__).resolve().parents[1]


def test_kazakhstan_map_mask_is_valid_and_covers_the_world_outside_country():
    document = json.loads(
        (ROOT / "frontend/public/data/kazakhstan-map-mask.geojson").read_text(
            encoding="utf-8"
        )
    )
    by_role = {
        feature["properties"]["role"]: shape(feature["geometry"])
        for feature in document["features"]
    }

    country = by_role["KAZAKHSTAN_BOUNDARY"]
    outside = by_role["OUTSIDE_KAZAKHSTAN_MASK"]
    assert country.is_valid and not country.is_empty
    assert outside.is_valid and not outside.is_empty
    assert country.bounds[0] < 47 and country.bounds[2] > 87
    assert country.bounds[1] < 41 and country.bounds[3] > 55
    assert country.intersection(outside).area < 1e-9
    polygons = list(country.geoms) if country.geom_type == "MultiPolygon" else [country]
    assert sum(len(polygon.interiors) for polygon in polygons) == 0
