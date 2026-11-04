"""Source-backed canonical geometries shared by the application map.

Reference features are not linked to canonical entities by proximity. An
explicit source ID or a reviewed identity match is required for publication.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from pyproj import CRS, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform


ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "spatial_representations"
MANIFESTS = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests"
ENTITY_IRI = re.compile(r"https://aiforenergy\.kz/id/entity/[A-Za-z0-9_-]+\Z")
ROLES = {"REPRESENTATIVE_POINT", "PHYSICAL_GEOMETRY", "OBSERVATION_LOCATION",
         "DERIVED_GEOMETRY", "ADMINISTRATIVE_GEOMETRY", "SENSOR_COVERAGE",
         "EO_ANALYSIS_ZONE"}
PHYSICAL_TYPES = {
    "river": {"LineString", "MultiLineString"},
    "reservoir": {"Polygon", "MultiPolygon"},
    "lake": {"Polygon", "MultiPolygon"},
    "basin": {"Polygon", "MultiPolygon"},
    "station": {"Point"},
    "hpp": {"Point"},
    "dam": {"Point", "LineString"},
}


@lru_cache(maxsize=64)
def _file_checksum(path: str, mtime_ns: int, size: int) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_manifest(asset_id: str, manifests: Path) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", asset_id):
        raise ValueError("INVALID_SOURCE_ASSET_ID")
    for path in manifests.rglob("*.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if document.get("asset_id") == asset_id:
            source_path = Path(document.get("stored_path") or "")
            checksum = str(document.get("sha256") or "")
            if not source_path.is_file() and re.fullmatch(r"[0-9a-f]{64}", checksum):
                # Historic Windows/Linux paths remain provenance, while the
                # content-addressed object travels with the active Bronze store.
                object_dir = manifests.parent / "objects" / checksum[:2] / checksum
                source_path = next(
                    (candidate for candidate in sorted(object_dir.glob("original.*"))
                     if candidate.is_file()), source_path,
                )
            if not source_path.is_file() or not document.get("sha256"):
                raise ValueError("SOURCE_ASSET_CHECKSUM_MISMATCH")
            stat = source_path.stat()
            if _file_checksum(str(source_path), stat.st_mtime_ns, stat.st_size) != document["sha256"]:
                raise ValueError("SOURCE_ASSET_CHECKSUM_MISMATCH")
            return {**document, "stored_path": str(source_path.resolve())}
    raise ValueError("SOURCE_ASSET_NOT_FOUND")


def _supersede_prior_versions(current: dict, store: Path) -> None:
    """Keep one active version per entity, role, and source dataset."""
    for path in store.glob("spatial-*.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (
            document.get("spatial_id") == current.get("spatial_id")
            or document.get("validation_status") != "VALIDATED"
            or document.get("canonical_entity_iri") != current.get("canonical_entity_iri")
            or document.get("geometry_role") != current.get("geometry_role")
            or document.get("source_dataset") != current.get("source_dataset")
        ):
            continue
        document["validation_status"] = "SUPERSEDED"
        document["superseded_by_spatial_id"] = current["spatial_id"]
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temporary, path)


def register_representation(*, canonical_entity_iri: str, entity_type: str,
                            geometry_role: str, geometry: dict, source_asset_id: str,
                            source_dataset: str, source_feature_id: str,
                            mapping_method: str, identity_basis: str,
                            reviewer: str, store: Path = STORE,
                            manifests: Path = MANIFESTS,
                            supersede_existing: bool = False) -> dict:
    """Publish a reviewed representation with an intact registered Raw source."""
    if not ENTITY_IRI.fullmatch(canonical_entity_iri):
        raise ValueError("INVALID_CANONICAL_ENTITY")
    if geometry_role not in ROLES or geometry_role != "PHYSICAL_GEOMETRY":
        raise ValueError("PHYSICAL_SOURCE_GEOMETRY_REQUIRED")
    kind = entity_type.casefold()
    polygon = shape(geometry)
    if (kind not in PHYSICAL_TYPES or polygon.geom_type not in PHYSICAL_TYPES[kind]
            or polygon.is_empty or not polygon.is_valid):
        raise ValueError("GEOMETRY_TYPE_MISMATCH")
    if (mapping_method not in {"EXPLICIT_SOURCE_ID", "REVIEWED_IDENTITY_MATCH"}
            or not source_dataset.strip() or not source_feature_id.strip()
            or len(identity_basis.strip()) < 20 or not reviewer.strip()):
        raise ValueError("SOURCE_IDENTITY_REVIEW_REQUIRED")
    source = _source_manifest(source_asset_id, manifests)
    normalized = mapping(polygon)
    checksum = hashlib.sha256(json.dumps(normalized, sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()
    spatial_id = "spatial-" + hashlib.sha256(
        f"{canonical_entity_iri}|{source_asset_id}|{source_feature_id}|{checksum}".encode()
    ).hexdigest()[:24]
    document = {
        "spatial_id": spatial_id, "canonical_entity_iri": canonical_entity_iri,
        "entity_type": kind, "geometry_role": geometry_role,
        "geometry_type": polygon.geom_type, "geometry": normalized, "crs": "EPSG:4326",
        "source_asset_id": source_asset_id, "source_dataset": source_dataset,
        "source_feature_id": source_feature_id, "validation_status": "VALIDATED",
        "mapping_method": mapping_method, "identity_basis": identity_basis.strip(),
        "reviewer": reviewer.strip(), "retrieved_at": source.get("retrieved_at"),
        "source_checksum": source["sha256"], "checksum": checksum,
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    store.mkdir(parents=True, exist_ok=True)
    target = store / f"{spatial_id}.json"
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        if previous["checksum"] != checksum:
            raise ValueError("SPATIAL_ID_COLLISION")
        if supersede_existing:
            _supersede_prior_versions(previous, store)
        return previous
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, target)
    if supersede_existing:
        _supersede_prior_versions(document, store)
    return document


def preferred_physical_geometry(entity_iri: str, *, store: Path = STORE,
                                manifests: Path = MANIFESTS) -> dict | None:
    if not ENTITY_IRI.fullmatch(entity_iri) or not store.is_dir():
        return None
    matches = []
    for path in store.glob("spatial-*.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        if (document.get("canonical_entity_iri") != entity_iri
                or document.get("validation_status") != "VALIDATED"
                or document.get("geometry_role") != "PHYSICAL_GEOMETRY"):
            continue
        geometry = shape(document["geometry"])
        checksum = hashlib.sha256(json.dumps(mapping(geometry), sort_keys=True,
                                             separators=(",", ":")).encode()).hexdigest()
        if checksum != document["checksum"] or geometry.geom_type not in PHYSICAL_TYPES.get(document["entity_type"], set()):
            raise ValueError("SPATIAL_GEOMETRY_CHECKSUM_MISMATCH")
        source = _source_manifest(document["source_asset_id"], manifests)
        if source["sha256"] != document["source_checksum"]:
            raise ValueError("SPATIAL_SOURCE_VERSION_MISMATCH")
        matches.append(document)
    if len(matches) > 1:
        raise ValueError("MULTIPLE_APPROVED_GEOMETRIES_REQUIRE_VERSION_SELECTION")
    return matches[0] if matches else None


def register_river_analysis_zone(*, physical_representation: dict,
                                 buffer_m: float = 500.0,
                                 segment_radius_m: float = 9_000.0, reviewer: str,
                                 store: Path = STORE,
                                 manifests: Path = MANIFESTS,
                                 supersede_existing: bool = False) -> dict:
    """Create a bounded EO search corridor without calling it a river bank."""
    if not 50 <= buffer_m <= 5_000:
        raise ValueError("INVALID_RIVER_BUFFER")
    if not 1_000 <= segment_radius_m <= 50_000:
        raise ValueError("INVALID_RIVER_SEGMENT_RADIUS")
    if (physical_representation.get("entity_type") != "river"
            or physical_representation.get("geometry_role") != "PHYSICAL_GEOMETRY"
            or physical_representation.get("validation_status") != "VALIDATED"):
        raise ValueError("VALIDATED_RIVER_LINE_REQUIRED")
    if not reviewer.strip():
        raise ValueError("SOURCE_IDENTITY_REVIEW_REQUIRED")
    source = _source_manifest(physical_representation["source_asset_id"], manifests)
    if source["sha256"] != physical_representation.get("source_checksum"):
        raise ValueError("SPATIAL_SOURCE_VERSION_MISMATCH")
    line = shape(physical_representation["geometry"])
    if line.geom_type not in {"LineString", "MultiLineString"} or line.is_empty or not line.is_valid:
        raise ValueError("VALIDATED_RIVER_LINE_REQUIRED")
    longitude, latitude = line.centroid.x, line.centroid.y
    utm = CRS.from_dict({"proj": "utm", "zone": int((longitude + 180) // 6) + 1,
                         "south": latitude < 0})
    forward = Transformer.from_crs("EPSG:4326", utm, always_xy=True).transform
    backward = Transformer.from_crs(utm, "EPSG:4326", always_xy=True).transform
    projected = transform(forward, line)
    anchor = projected.representative_point()
    pilot_segment = projected.intersection(anchor.buffer(segment_radius_m))
    corridor = transform(backward, pilot_segment.buffer(buffer_m))
    normalized = mapping(corridor)
    checksum = hashlib.sha256(json.dumps(normalized, sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()
    entity_iri = physical_representation["canonical_entity_iri"]
    spatial_id = "spatial-" + hashlib.sha256(
        f"{entity_iri}|{physical_representation['spatial_id']}|{buffer_m}|{segment_radius_m}|{checksum}".encode()
    ).hexdigest()[:24]
    document = {
        "spatial_id": spatial_id, "canonical_entity_iri": entity_iri,
        "entity_type": "river", "geometry_role": "EO_ANALYSIS_ZONE",
        "geometry_type": corridor.geom_type, "geometry": normalized, "crs": "EPSG:4326",
        "source_asset_id": physical_representation["source_asset_id"],
        "source_dataset": physical_representation["source_dataset"],
        "source_feature_id": physical_representation["source_feature_id"],
        "validation_status": "VALIDATED", "mapping_method": "DERIVED_FROM_PHYSICAL_LINE",
        "identity_basis": physical_representation["identity_basis"], "reviewer": reviewer.strip(),
        "derived_from_spatial_id": physical_representation["spatial_id"],
        "derivation_method": "LOCAL_UTM_PILOT_SEGMENT_BUFFER",
        "buffer_m": float(buffer_m), "segment_radius_m": float(segment_radius_m),
        "interpretation": "Representative pilot surface-water search corridor; not a mapped river bank or total river area",
        "retrieved_at": source.get("retrieved_at"), "source_checksum": source["sha256"],
        "checksum": checksum, "published_at": datetime.now(timezone.utc).isoformat(),
    }
    store.mkdir(parents=True, exist_ok=True)
    target = store / f"{spatial_id}.json"
    if not target.exists():
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, target)
    if supersede_existing:
        _supersede_prior_versions(document, store)
    return document


def register_waterbody_analysis_zone(*, physical_representation: dict,
                                     radius_m: float = 8_000.0,
                                     reviewer: str, store: Path = STORE,
                                     manifests: Path = MANIFESTS,
                                     supersede_existing: bool = False) -> dict:
    """Create a bounded EO sample AOI for a waterbody too large for one raster window."""
    if not 1_000 <= radius_m <= 10_000:
        raise ValueError("INVALID_WATERBODY_ANALYSIS_RADIUS")
    if (physical_representation.get("entity_type") not in {"lake", "reservoir"}
            or physical_representation.get("geometry_role") != "PHYSICAL_GEOMETRY"
            or physical_representation.get("validation_status") != "VALIDATED"):
        raise ValueError("VALIDATED_WATERBODY_POLYGON_REQUIRED")
    if not reviewer.strip():
        raise ValueError("SOURCE_IDENTITY_REVIEW_REQUIRED")
    source = _source_manifest(physical_representation["source_asset_id"], manifests)
    if source["sha256"] != physical_representation.get("source_checksum"):
        raise ValueError("SPATIAL_SOURCE_VERSION_MISMATCH")
    polygon = shape(physical_representation["geometry"])
    if polygon.geom_type not in {"Polygon", "MultiPolygon"} or polygon.is_empty or not polygon.is_valid:
        raise ValueError("VALIDATED_WATERBODY_POLYGON_REQUIRED")
    longitude, latitude = polygon.representative_point().coords[0]
    utm = CRS.from_dict({"proj": "utm", "zone": int((longitude + 180) // 6) + 1,
                         "south": latitude < 0})
    forward = Transformer.from_crs("EPSG:4326", utm, always_xy=True).transform
    backward = Transformer.from_crs(utm, "EPSG:4326", always_xy=True).transform
    projected = transform(forward, polygon)
    zone = transform(backward, projected.intersection(
        projected.representative_point().buffer(radius_m)
    ))
    normalized = mapping(zone)
    checksum = hashlib.sha256(json.dumps(normalized, sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()
    entity_iri = physical_representation["canonical_entity_iri"]
    spatial_id = "spatial-" + hashlib.sha256(
        f"{entity_iri}|{physical_representation['spatial_id']}|waterbody|{radius_m}|{checksum}".encode()
    ).hexdigest()[:24]
    document = {
        "spatial_id": spatial_id, "canonical_entity_iri": entity_iri,
        "entity_type": physical_representation["entity_type"],
        "geometry_role": "EO_ANALYSIS_ZONE", "geometry_type": zone.geom_type,
        "geometry": normalized, "crs": "EPSG:4326",
        "source_asset_id": physical_representation["source_asset_id"],
        "source_dataset": physical_representation["source_dataset"],
        "source_feature_id": physical_representation["source_feature_id"],
        "validation_status": "VALIDATED", "mapping_method": "DERIVED_FROM_PHYSICAL_POLYGON",
        "identity_basis": physical_representation["identity_basis"], "reviewer": reviewer.strip(),
        "derived_from_spatial_id": physical_representation["spatial_id"],
        "derivation_method": "LOCAL_UTM_REPRESENTATIVE_POINT_INTERSECTION",
        "radius_m": float(radius_m),
        "interpretation": "Bounded representative EO sampling zone; not the total waterbody extent",
        "retrieved_at": source.get("retrieved_at"), "source_checksum": source["sha256"],
        "checksum": checksum, "published_at": datetime.now(timezone.utc).isoformat(),
    }
    store.mkdir(parents=True, exist_ok=True)
    target = store / f"{spatial_id}.json"
    if not target.exists():
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, target)
    if supersede_existing:
        _supersede_prior_versions(document, store)
    return document


def preferred_analysis_zone(entity_iri: str, *, store: Path = STORE,
                            manifests: Path = MANIFESTS) -> dict | None:
    if not ENTITY_IRI.fullmatch(entity_iri) or not store.is_dir():
        return None
    matches = []
    for path in store.glob("spatial-*.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        if (document.get("canonical_entity_iri") != entity_iri
                or document.get("geometry_role") != "EO_ANALYSIS_ZONE"
                or document.get("validation_status") != "VALIDATED"):
            continue
        geometry = shape(document["geometry"])
        checksum = hashlib.sha256(json.dumps(mapping(geometry), sort_keys=True,
                                             separators=(",", ":")).encode()).hexdigest()
        if checksum != document.get("checksum") or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError("SPATIAL_GEOMETRY_CHECKSUM_MISMATCH")
        source = _source_manifest(document["source_asset_id"], manifests)
        if source["sha256"] != document.get("source_checksum"):
            raise ValueError("SPATIAL_SOURCE_VERSION_MISMATCH")
        matches.append(document)
    if len(matches) > 1:
        raise ValueError("MULTIPLE_APPROVED_GEOMETRIES_REQUIRE_VERSION_SELECTION")
    return matches[0] if matches else None
