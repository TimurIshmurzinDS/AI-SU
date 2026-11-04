"""Versioned analytical AOI contracts for full-extent open-water processing.

The registry deliberately separates a physical reference geometry from a
search envelope.  A centroid, a handful of map control points, or a pilot
corridor can be useful evidence, but can never be promoted to a complete
reference boundary by this module.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from pyproj import CRS, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform as transform_geometry

AREA_CRS = "EPSG:6933"
OBJECT_SCOPES = {"BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"}
GEOMETRY_ROLES = {
    "PHYSICAL_REFERENCE_GEOMETRY",
    "SEARCH_ENVELOPE",
    "ANALYTICAL_BOUNDARY",
}
INCOMPLETE_EVIDENCE = {
    "POINT_ONLY",
    "CENTROID_ONLY",
    "CONTROL_POINTS_ONLY",
    "CONTROL_POINTS_DERIVED_POLYGON",
    "PILOT_CORRIDOR",
    "LINE_DERIVED_CORRIDOR",
}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DEFAULT_REGISTRY_ROOT = Path(__file__).resolve().parents[1] / "resources" / "open-water-aois"


def _polygon(value: dict):
    geometry = shape(value)
    if geometry.geom_type not in {"Polygon", "MultiPolygon"} or geometry.is_empty or not geometry.is_valid:
        raise ValueError("AOI_VALID_POLYGON_REQUIRED")
    west, south, east, north = geometry.bounds
    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
        raise ValueError("AOI_COORDINATES_INVALID")
    return geometry.normalize()


def _canonical_geometry(value: dict) -> tuple[dict, str]:
    canonical = mapping(_polygon(value))
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return canonical, hashlib.sha256(payload).hexdigest()


def _validate_source(source: dict) -> dict:
    required = {
        "source_name", "source_url", "source_sha256", "retrieved_at",
        "evidence_geometry_kind",
    }
    if not isinstance(source, dict) or required - set(source):
        raise ValueError("AOI_SOURCE_PROVENANCE_REQUIRED")
    url = urlparse(str(source["source_url"]))
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("AOI_SOURCE_URL_INVALID")
    if not SHA256.fullmatch(str(source["source_sha256"])):
        raise ValueError("AOI_SOURCE_SHA256_INVALID")
    if not str(source["source_name"]).strip() or not str(source["retrieved_at"]).strip():
        raise ValueError("AOI_SOURCE_PROVENANCE_REQUIRED")
    return dict(source)


def build_component(*, component_id: str, object_scope: str, geometry_role: str,
                    geometry: dict, source: dict, method: str,
                    limitations: list[str], complete_reference_geometry: bool,
                    country_clip: dict | None = None,
                    analysis_policy: dict | None = None) -> dict:
    """Validate and canonicalize one independently measurable AOI component."""
    if not component_id.strip() or object_scope not in OBJECT_SCOPES:
        raise ValueError("AOI_OBJECT_SCOPE_INVALID")
    if geometry_role not in GEOMETRY_ROLES:
        raise ValueError("AOI_GEOMETRY_ROLE_INVALID")
    provenance = _validate_source(source)
    evidence_kind = str(provenance["evidence_geometry_kind"]).upper()
    if complete_reference_geometry and evidence_kind in INCOMPLETE_EVIDENCE:
        raise ValueError("INCOMPLETE_EVIDENCE_CANNOT_BE_COMPLETE_REFERENCE")
    if complete_reference_geometry and geometry_role == "SEARCH_ENVELOPE":
        raise ValueError("SEARCH_ENVELOPE_CANNOT_BE_COMPLETE_REFERENCE")
    if not str(method).strip() or not limitations or any(not str(item).strip() for item in limitations):
        raise ValueError("AOI_METHOD_AND_LIMITATIONS_REQUIRED")
    canonical, checksum = _canonical_geometry(geometry)
    projected = transform_geometry(
        Transformer.from_crs("EPSG:4326", AREA_CRS, always_xy=True).transform,
        shape(canonical),
    )
    if projected.area <= 0:
        raise ValueError("AOI_AREA_INVALID")
    result = {
        "component_id": component_id.strip(),
        "object_scope": object_scope,
        "geometry_role": geometry_role,
        "geometry": canonical,
        "crs": "EPSG:4326",
        "area_crs": AREA_CRS,
        "area_km2": round(projected.area / 1_000_000, 6),
        "geometry_sha256": checksum,
        "source": provenance,
        "method": str(method).strip(),
        "limitations": [str(item).strip() for item in limitations],
        "complete_reference_geometry": bool(complete_reference_geometry),
    }
    if country_clip is not None:
        result["country_clip"] = dict(country_clip)
    if analysis_policy is not None:
        association = analysis_policy.get("target_association")
        if association not in {"CONNECTED_TO_REFERENCE_SEED", "ALL_CLASSIFIED_WATER_WITHIN_AOI"}:
            raise ValueError("AOI_ANALYSIS_POLICY_INVALID")
        if association == "CONNECTED_TO_REFERENCE_SEED" and not analysis_policy.get("reference_component_id"):
            raise ValueError("AOI_REFERENCE_COMPONENT_REQUIRED")
        result["analysis_policy"] = dict(analysis_policy)
    return result


def metric_buffer(geometry: dict, distance_m: float) -> dict:
    """Buffer in a local azimuthal-equidistant CRS and return EPSG:4326."""
    source = shape(geometry)
    if source.is_empty or source.geom_type not in {
        "LineString", "MultiLineString", "Polygon", "MultiPolygon"
    }:
        raise ValueError("AOI_BUFFER_GEOMETRY_INVALID")
    if not 0 < float(distance_m) <= 50_000:
        raise ValueError("AOI_BUFFER_DISTANCE_INVALID")
    centroid = source.centroid
    local = CRS.from_proj4(
        f"+proj=aeqd +lat_0={centroid.y:.10f} +lon_0={centroid.x:.10f} "
        "+datum=WGS84 +units=m +no_defs"
    )
    forward = Transformer.from_crs("EPSG:4326", local, always_xy=True).transform
    backward = Transformer.from_crs(local, "EPSG:4326", always_xy=True).transform
    buffered = transform_geometry(backward, transform_geometry(forward, source).buffer(float(distance_m)))
    return mapping(buffered.normalize())


def clip_geometry(geometry: dict, clipping_geometry: dict) -> dict:
    target = shape(geometry)
    clip = _polygon(clipping_geometry)
    result = target.intersection(clip)
    if result.is_empty:
        raise ValueError("AOI_COUNTRY_CLIP_EMPTY")
    if result.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("AOI_COUNTRY_CLIP_NOT_POLYGON")
    return mapping(result.normalize())


def build_registry(components: list[dict], *, registry_version: str) -> dict:
    """Build a deterministic manifest without creating a combined target."""
    if not str(registry_version).strip():
        raise ValueError("AOI_REGISTRY_VERSION_REQUIRED")
    ids = [str(item.get("component_id") or "") for item in components]
    if len(ids) != len(set(ids)):
        raise ValueError("AOI_COMPONENT_ID_DUPLICATE")
    scopes = {str(item.get("object_scope") or "") for item in components}
    missing = OBJECT_SCOPES - scopes
    if missing:
        raise ValueError("AOI_REQUIRED_SCOPES_MISSING:" + ",".join(sorted(missing)))
    if not scopes <= OBJECT_SCOPES:
        raise ValueError("AOI_OBJECT_SCOPE_INVALID")
    ordered = sorted(components, key=lambda item: str(item["component_id"]))
    payload = json.dumps(ordered, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {
        "schema": "ai-su-open-water-aoi-registry/v1",
        "registry_version": str(registry_version).strip(),
        "analysis_contract": "DISTINCT_TARGETS_NO_AREA_CONFLATION",
        "object_scopes": sorted(scopes),
        "components": ordered,
        "components_sha256": hashlib.sha256(payload).hexdigest(),
    }


def load_registry(root: Path = DEFAULT_REGISTRY_ROOT) -> dict:
    """Load compact manifest plus GeoJSON and verify both before use."""
    root = Path(root)
    manifest = json.loads((root / "aoi-registry-v1.json").read_text(encoding="utf-8"))
    geojson = json.loads((root / "aoi-registry-v1.geojson").read_text(encoding="utf-8"))
    if (manifest.get("schema") != "ai-su-open-water-aoi-registry/v1"
            or geojson.get("type") != "FeatureCollection"
            or manifest.get("registry_version") != geojson.get("registry_version")
            or manifest.get("components_sha256") != geojson.get("components_sha256")):
        raise ValueError("AOI_REGISTRY_DOCUMENT_MISMATCH")
    summaries = {item.get("component_id"): item for item in manifest.get("components", [])}
    if None in summaries or len(summaries) != len(manifest.get("components", [])):
        raise ValueError("AOI_REGISTRY_COMPONENT_MANIFEST_INVALID")
    components = []
    for feature in geojson.get("features", []):
        properties = dict(feature.get("properties") or {})
        component_id = properties.get("component_id")
        summary = summaries.get(component_id)
        if summary is None:
            raise ValueError("AOI_REGISTRY_COMPONENT_MANIFEST_INVALID")
        canonical, checksum = _canonical_geometry(feature.get("geometry") or {})
        if checksum != properties.get("geometry_sha256"):
            raise ValueError("AOI_REGISTRY_GEOMETRY_CHECKSUM_MISMATCH")
        expected = {key: value for key, value in summary.items() if key != "geometry_ref"}
        if expected != properties:
            raise ValueError("AOI_REGISTRY_COMPONENT_METADATA_MISMATCH")
        components.append({**properties, "geometry": canonical})
    if len(components) != len(summaries):
        raise ValueError("AOI_REGISTRY_COMPONENT_MANIFEST_INVALID")
    components.sort(key=lambda item: str(item["component_id"]))
    payload = json.dumps(components, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(payload).hexdigest() != manifest["components_sha256"]:
        raise ValueError("AOI_REGISTRY_COMPONENTS_CHECKSUM_MISMATCH")
    return {**manifest, "components": components}


def select_component(registry: dict, *, component_id: str | None = None,
                     object_scope: str | None = None,
                     geometry_role: str | None = None) -> dict:
    if not any((component_id, object_scope, geometry_role)):
        raise ValueError("AOI_COMPONENT_SELECTION_REQUIRED")
    matches = [item for item in registry.get("components", [])
               if (component_id is None or item.get("component_id") == component_id)
               and (object_scope is None or item.get("object_scope") == object_scope)
               and (geometry_role is None or item.get("geometry_role") == geometry_role)]
    if not matches:
        raise ValueError("AOI_COMPONENT_NOT_FOUND")
    if len(matches) != 1:
        raise ValueError("AOI_COMPONENT_SELECTION_AMBIGUOUS")
    return matches[0]


def job_provenance(component: dict) -> dict:
    source = component.get("source") or {}
    return {
        "source": source.get("source_url"),
        "scope": component.get("object_scope"),
        "component_id": component.get("component_id"),
        "geometry_role": component.get("geometry_role"),
        "geometry_sha256": component.get("geometry_sha256"),
        "complete_reference_geometry": component.get("complete_reference_geometry", False),
        "method": component.get("method"),
        "limitations": component.get("limitations"),
        "analysis_policy": component.get("analysis_policy") or {
            "target_association": "ALL_CLASSIFIED_WATER_WITHIN_AOI"
        },
    }
