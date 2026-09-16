"""Convert the local geometry-only basin shapefile to WGS84 GeoJSON.

The supplied ESRI dataset has SHP/SHX/PRJ geometry but no DBF attribute file,
so this deliberately reads only Polygon geometry and publishes no inferred
names or administrative attributes.
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_ROOT / "mapshape" / "basin_data.shp"
DESTINATION = PROJECT_ROOT / "qgis" / "data" / "generated" / "basin_boundary.geojson"
WEB_MERCATOR_RADIUS = 6_378_137.0


def _to_wgs84(x: float, y: float) -> list[float]:
    lon = math.degrees(x / WEB_MERCATOR_RADIUS)
    lat = math.degrees(2 * math.atan(math.exp(y / WEB_MERCATOR_RADIUS)) - math.pi / 2)
    return [round(lon, 7), round(lat, 7)]


def _signed_area(ring: list[list[float]]) -> float:
    return sum(
        ring[index][0] * ring[(index + 1) % len(ring)][1]
        - ring[(index + 1) % len(ring)][0] * ring[index][1]
        for index in range(len(ring))
    ) / 2


def read_polygons(path: Path = SOURCE) -> list[list[list[list[float]]]]:
    data = path.read_bytes()
    if len(data) < 100 or struct.unpack(">i", data[:4])[0] != 9994:
        raise ValueError(f"Invalid ESRI shapefile: {path}")
    if struct.unpack("<i", data[32:36])[0] != 5:
        raise ValueError("Basin source must contain Polygon geometry")

    polygons: list[list[list[list[float]]]] = []
    offset = 100
    while offset + 8 <= len(data):
        _, words = struct.unpack(">2i", data[offset:offset + 8])
        record = data[offset + 8:offset + 8 + words * 2]
        offset += 8 + words * 2
        if len(record) < 44 or struct.unpack("<i", record[:4])[0] != 5:
            continue
        part_count, point_count = struct.unpack("<2i", record[36:44])
        parts_start = 44
        points_start = parts_start + part_count * 4
        part_indexes = list(struct.unpack(f"<{part_count}i", record[parts_start:points_start]))
        point_values = struct.unpack(f"<{point_count * 2}d", record[points_start:points_start + point_count * 16])
        points = [_to_wgs84(point_values[i], point_values[i + 1]) for i in range(0, len(point_values), 2)]
        rings = [
            points[start:(part_indexes[index + 1] if index + 1 < part_count else point_count)]
            for index, start in enumerate(part_indexes)
        ]
        grouped: list[list[list[list[float]]]] = []
        for ring in rings:
            if not grouped or _signed_area(ring) < 0:
                grouped.append([ring])
            else:
                grouped[-1].append(ring)
        polygons.extend(grouped)
    return polygons


def export(source: Path = SOURCE, destination: Path = DESTINATION) -> int:
    polygons = read_polygons(source)
    document = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "id": "ile-balkhash-basin-boundary",
            "properties": {
                "label": "Иле–Балхашский бассейн",
                "source": "mapshape/basin_data.shp",
                "source_crs": "EPSG:3857",
            },
            "geometry": {"type": "MultiPolygon", "coordinates": polygons},
        }],
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(polygons)


if __name__ == "__main__":
    print(json.dumps({"polygons": export(), "output": str(DESTINATION)}, ensure_ascii=False))
