"""Convert the local geometry-only basin shapefile to WGS84 GeoJSON.

The source arrived without a DBF. A deterministic geometry-only DBF is emitted
with record identifiers so ordinary shapefile readers can open the complete
sidecar set; no names or administrative attributes are inferred.
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_ROOT / "mapshape" / "basin_data.shp"
DESTINATION = PROJECT_ROOT / "qgis" / "data" / "generated" / "basin_boundary.geojson"
DBF_DESTINATION = SOURCE.with_suffix(".dbf")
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


def write_geometry_dbf(source: Path = SOURCE, destination: Path = DBF_DESTINATION) -> int:
    """Write a minimal dBase III table aligned to the immutable SHX records."""
    shx = source.with_suffix(".shx").read_bytes()
    if len(shx) < 100 or (len(shx) - 100) % 8:
        raise ValueError(f"Invalid ESRI shapefile index: {source.with_suffix('.shx')}")
    record_count = (len(shx) - 100) // 8
    field_length = 20
    header_length = 32 + 32 + 1
    record_length = 1 + field_length
    header = bytearray(32)
    header[0:4] = bytes((0x03, 100, 1, 1))
    header[4:8] = struct.pack("<I", record_count)
    header[8:10] = struct.pack("<H", header_length)
    header[10:12] = struct.pack("<H", record_length)
    field = bytearray(32)
    field[0:11] = b"SOURCE_ID\x00\x00"
    field[11] = ord("C")
    field[16] = field_length
    records = b"".join(
        b" " + f"BASIN_{index:04d}".encode("ascii").ljust(field_length, b" ")
        for index in range(1, record_count + 1)
    )
    destination.write_bytes(bytes(header) + bytes(field) + b"\r" + records + b"\x1a")
    return record_count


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
    write_geometry_dbf(source)
    return len(polygons)


if __name__ == "__main__":
    print(json.dumps({"polygons": export(), "output": str(DESTINATION)}, ensure_ascii=False))
