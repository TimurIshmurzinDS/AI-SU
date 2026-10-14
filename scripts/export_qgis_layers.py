"""Export current real map features as read-only GeoJSON QGIS snapshots."""

from __future__ import annotations

import argparse
import json
import math
import os
import time
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.map_service import map_features, reference_hydrography  # noqa: E402


CATEGORIES = ("hpp", "station", "reservoir", "river", "river_point", "lake", "other")
NETWORK_LAYER = "semantic_relation_links"
REFERENCE_LAYERS = {
    "river_reach": "reference_rivers",
    "lake_polygon": "reference_lakes",
    "reservoir_polygon": "reference_reservoirs",
}
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "qgis" / "data" / "generated"
MAX_PROPERTY_STRING_LENGTH = 4096

# Source rows can contain credentials, free-form documents, or other fields not
# intended for publication.  Only these known, scalar attributes may leave the
# application data layer in a generated GeoJSON snapshot.
SAFE_DETAIL_PROPERTIES = {
    "basin",
    "canonical_name",
    "capacity_mw",
    "commissioning_year",
    "country",
    "district",
    "entity_id",
    "entity_name",
    "facility_id",
    "facility_name",
    "facility_type",
    "feature_type",
    "gem_location_id",
    "hydropower_type",
    "installed_capacity_mw",
    "lake_name",
    "latitude",
    "location_wkt",
    "longitude",
    "name",
    "object_id",
    "object_type",
    "owner",
    "project_name",
    "region",
    "reservoir_name",
    "river",
    "river_name",
    "station_id",
    "station_name",
    "station_type",
    "status",
    "technology_name",
    "technology_type",
    "title",
    "type",
}

CORE_PROPERTIES = (
    "id",
    "label",
    "type",
    "category",
    "category_label",
    "canonical_entity_id",
    "source",
    "source_kind",
    "dataset",
    "dataset_label",
    "iri",
    "geometry_role",
    "geometry_type",
)


def _safe_scalar(value: Any) -> str | int | float | bool | None:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str) and len(value) <= MAX_PROPERTY_STRING_LENGTH:
        return value
    return None


def _coordinate(feature: Mapping[str, Any]) -> tuple[float, float] | None:
    try:
        lat = float(feature.get("lat"))
        lon = float(feature.get("lon"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(lat) or not math.isfinite(lon):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lon, lat


def _published_properties(feature: Mapping[str, Any], category: str) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for key in CORE_PROPERTIES:
        value = category if key == "category" else feature.get(key)
        safe_value = _safe_scalar(value)
        if safe_value is not None:
            properties[key] = safe_value

    raw_details = feature.get("properties")
    if isinstance(raw_details, Sequence) and not isinstance(raw_details, (str, bytes)):
        for item in raw_details:
            if not isinstance(item, Mapping):
                continue
            raw_key = item.get("key")
            if not isinstance(raw_key, str):
                continue
            key = raw_key.strip().casefold()
            if key not in SAFE_DETAIL_PROPERTIES or key in properties:
                continue
            value = _safe_scalar(item.get("value"))
            if value is not None:
                properties[key] = value

    return properties


def build_collections(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Convert a map-service payload to six WGS84 point collections."""

    collections = {
        category: {"type": "FeatureCollection", "features": []}
        for category in CATEGORIES
    }
    raw_features = payload.get("features", [])
    if not isinstance(raw_features, Sequence) or isinstance(raw_features, (str, bytes)):
        raise ValueError("Map service returned an invalid features payload.")

    for feature in raw_features:
        if not isinstance(feature, Mapping):
            continue
        coordinate = _coordinate(feature)
        if coordinate is None:
            continue
        raw_category = feature.get("category")
        category = raw_category if raw_category in CATEGORIES else "other"
        geometry = feature.get("geometry")
        if not (
            feature.get("geometry_role") == "PHYSICAL_GEOMETRY"
            and isinstance(geometry, Mapping)
            and isinstance(geometry.get("type"), str)
            and isinstance(geometry.get("coordinates"), Sequence)
        ):
            geometry = {
                "type": "Point",
                "coordinates": [coordinate[0], coordinate[1]],
            }
        geojson_feature: dict[str, Any] = {
            "type": "Feature",
            "geometry": geometry,
            "properties": _published_properties(feature, category),
        }
        feature_id = _safe_scalar(feature.get("id"))
        if feature_id is not None:
            geojson_feature["id"] = feature_id
        collections[category]["features"].append(geojson_feature)

    return collections


def build_network_collection(payload: Mapping[str, Any]) -> dict[str, Any]:
    collection: dict[str, Any] = {"type": "FeatureCollection", "features": []}
    raw_links = payload.get("network_links", [])
    if not isinstance(raw_links, Sequence) or isinstance(raw_links, (str, bytes)):
        raise ValueError("Map service returned invalid network links.")
    for link in raw_links:
        if not isinstance(link, Mapping):
            continue
        geometry = link.get("geometry")
        if not (
            isinstance(geometry, Mapping)
            and geometry.get("type") in {"LineString", "MultiLineString"}
            and isinstance(geometry.get("coordinates"), Sequence)
        ):
            try:
                geometry = {"type": "LineString", "coordinates": [
                    [float(link["source_lon"]), float(link["source_lat"])],
                    [float(link["target_lon"]), float(link["target_lat"])],
                ]}
            except (KeyError, TypeError, ValueError):
                continue
        if not geometry.get("coordinates"):
            continue
        properties = {}
        for key in (
                "id", "source_iri", "target_iri", "source_label",
                "target_label", "predicate", "provenance",
                "relation_type", "evidence_type", "geometry_semantics",
                "rendering_mode", "station_role", "shared_river",
                "temporal_start", "temporal_end", "map_status", "blocker",
                "not_physical_infrastructure",
        ):
            raw_value = link.get(key)
            if key == "provenance" and isinstance(raw_value, (Mapping, list)):
                raw_value = json.dumps(raw_value, ensure_ascii=False, sort_keys=True)
            if (value := _safe_scalar(raw_value)) is not None:
                properties[key] = value
        collection["features"].append({
            "type": "Feature",
            "geometry": geometry,
            "properties": properties,
        })
    return collection


def _atomic_json_write(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(
                document,
                handle,
                ensure_ascii=False,
                allow_nan=False,
                indent=2,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(3):
            try:
                os.replace(temporary_path, path)
                temporary_path = None
                break
            except PermissionError:
                if attempt == 2:
                    # Docker Desktop can hold a Windows bind-mounted GeoJSON
                    # open and reject directory-entry replacement while still
                    # allowing the existing file to be updated. Keep the temp
                    # file until its fully flushed contents are copied.
                    path.write_bytes(temporary_path.read_bytes())
                    temporary_path.unlink(missing_ok=True)
                    temporary_path = None
                    break
                time.sleep(0.1)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def export_layers(
    *,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    limit: int = 7000,
    feature_provider: Callable[..., Mapping[str, Any]] | None = None,
    reference_provider: Callable[[], Mapping[str, Any]] | None = None,
) -> dict[str, int]:
    """Fetch map features and atomically publish one file per category."""

    provider = feature_provider or map_features
    payload = provider(limit=limit)
    if not isinstance(payload, Mapping):
        raise ValueError("Map service returned an invalid payload.")

    collections = build_collections(payload)
    destination = Path(output_dir)
    counts: dict[str, int] = {}
    for category in CATEGORIES:
        collection = collections[category]
        _atomic_json_write(destination / f"{category}.geojson", collection)
        counts[category] = len(collection["features"])
    network = build_network_collection(payload)
    _atomic_json_write(destination / f"{NETWORK_LAYER}.geojson", network)
    counts[NETWORK_LAYER] = len(network["features"])
    # A custom application feature provider is a unit-test/embedding seam; it
    # must not unexpectedly connect to the production DWH. Production calls
    # use both built-in providers, while callers can inject both explicitly.
    reference = (
        reference_provider()
        if reference_provider is not None
        else reference_hydrography() if feature_provider is None
        else None
    )
    if reference is None:
        return counts
    reference_features = reference.get("features") or []
    reference_counts = (reference.get("metadata") or {}).get("counts") or {}
    for feature_type, layer_name in REFERENCE_LAYERS.items():
        selected = [
            feature for feature in reference_features
            if (feature.get("properties") or {}).get("feature_type") == feature_type
        ]
        _atomic_json_write(destination / f"{layer_name}.geojson", {
            "type": "FeatureCollection", "features": selected,
        })
        counts[layer_name] = int(reference_counts.get(feature_type) or 0)
    return counts


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export real DWH/GraphDB map points for QGIS Server.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Destination directory (default: qgis/data/generated).",
    )
    parser.add_argument("--limit", type=int, default=7000)
    arguments = parser.parse_args(argv)
    if arguments.limit < 1 or arguments.limit > 10_000:
        parser.error("--limit must be between 1 and 10000")

    counts = export_layers(output_dir=arguments.output_dir, limit=arguments.limit)
    print(json.dumps({"output_dir": str(arguments.output_dir), "counts": counts}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
