"""Controlled, source-backed AOI ingestion; registration never auto-approves identity."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from pyproj import CRS, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform as transform_shape

from backend.analytics import service as graph_service
from .geometry import CanonicalAOI, ENTITY_IRI, validate_aoi
from .models import GeometryValidationRecord

ROOT = Path(__file__).resolve().parents[2]
REGISTRY_ROOT = ROOT / "AI-For-Energy-parser" / "storage" / "raw" / "eo_geometry"
MANIFEST_ROOT = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests" / "eo_geometry"
MAX_SOURCE_BYTES = 2_000_000
BESTYUBINSK_IRI = "https://aiforenergy.kz/id/entity/ent_915c347133995d788ac227c7036d722d"
# Secondary gazetteer/location screening only, NEVER an AOI boundary.
# https://en-gb.topographic-map.com/map-4pbqtp/Бестюбинское-водохранилище/
BESTYUBINSK_VICINITY = (78.82, 42.985, 78.97, 43.045)


def _entity_type(entity_iri: str) -> str:
    return str(graph_service.graph_entity(entity_iri).get("type") or "")


def _source_polygon(raw: bytes, input_crs: str) -> dict:
    if not raw or len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("GEOMETRY_SOURCE_SIZE_LIMIT")
    document = json.loads(raw)
    if document.get("type") == "FeatureCollection":
        features = document.get("features") or []
        if len(features) != 1:
            raise ValueError("EXACTLY_ONE_GEOMETRY_REQUIRED")
        geometry = features[0]["geometry"]
    elif document.get("type") == "Feature":
        geometry = document["geometry"]
    else:
        geometry = document
    crs = CRS.from_user_input(input_crs)
    polygon = shape(geometry)
    if polygon.geom_type not in {"Polygon", "MultiPolygon"} or not polygon.is_valid:
        raise ValueError("INVALID_SOURCE_POLYGON")
    if crs != CRS.from_epsg(4326):
        polygon = transform_shape(Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform, polygon)
    return mapping(polygon)


def ingest_source_geometry(raw: bytes, *, entity_iri: str, input_crs: str,
                           source: str, identity_basis: str,
                           source_asset_id: str | None = None,
                           published_at: str | None = None,
                           root: Path = REGISTRY_ROOT,
                           manifest_root: Path = MANIFEST_ROOT,
                           entity_type_lookup=_entity_type) -> GeometryValidationRecord:
    if not ENTITY_IRI.fullmatch(entity_iri) or entity_type_lookup(entity_iri).casefold() not in {"reservoir", "lake"}:
        raise ValueError("CANONICAL_RESERVOIR_REQUIRED")
    parsed_source = urlparse(source)
    if (parsed_source.scheme != "https" or not parsed_source.hostname or parsed_source.username
            or parsed_source.password or parsed_source.query or parsed_source.fragment
            or len(identity_basis.strip()) < 20):
        raise ValueError("SOURCE_AND_IDENTITY_BASIS_REQUIRED")
    polygon = _source_polygon(raw, input_crs)
    aoi = validate_aoi(entity_iri, polygon, source)
    if entity_iri == BESTYUBINSK_IRI and not 0.1 <= aoi.area_km2 <= 100:
        raise ValueError("BESTYUBINSK_IDENTITY_AREA_SCREEN")
    if entity_iri == BESTYUBINSK_IRI:
        lon, lat = shape(polygon).centroid.coords[0]
        west, south, east, north = BESTYUBINSK_VICINITY
        if not west <= lon <= east or not south <= lat <= north:
            raise ValueError("BESTYUBINSK_IDENTITY_LOCATION_SCREEN")
    canonical = json.dumps(polygon, sort_keys=True, separators=(",", ":")).encode()
    checksum = hashlib.sha256(canonical).hexdigest()
    source_checksum = hashlib.sha256(raw).hexdigest()
    geometry_id = "geom-" + hashlib.sha256(canonical + source_checksum.encode()).hexdigest()[:24]
    now = datetime.now(timezone.utc).isoformat()
    asset_id = "asset-eo-geometry-" + geometry_id[5:]
    record = GeometryValidationRecord(
        geometry_id, entity_iri.rsplit("/", 1)[-1], "PENDING_REVIEW", aoi.area_km2,
        "EPSG:4326", source, asset_id,
        ("polygon valid; exact water-body identity requires human/source review",
         "AOI boundary is not a measured water-area result",
         "centroid screened against independent published vicinity, not used as AOI"), checksum, now,
        published_at, identity_basis.strip(), None,
        geometry_type=shape(polygon).geom_type,
        provenance={"source_url": source, "source_asset_id": asset_id,
                    "upstream_source_asset_id": source_asset_id,
                    "acquisition_mode": "operator_supplied_file_not_remote_download",
                    "retrieved_at": now, "published_at": published_at,
                    "source_sha256": source_checksum, "normalized_polygon_sha256": checksum,
                    "identity_screen_source": "https://en-gb.topographic-map.com/map-4pbqtp/Бестюбинское-водохранилище/"},
    )
    root.mkdir(parents=True, exist_ok=True)
    manifest_root.mkdir(parents=True, exist_ok=True)
    geometry_path = root / f"{geometry_id}.geojson"
    source_path = root / f"{geometry_id}.source.geojson"
    record_path = root / f"{geometry_id}.validation.json"
    if geometry_path.exists() and hashlib.sha256(geometry_path.read_bytes()).hexdigest() != checksum:
        raise ValueError("GEOMETRY_ID_COLLISION")
    geometry_path.write_bytes(canonical)
    source_path.write_bytes(raw)
    record_path.write_text(json.dumps(asdict(record), ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "asset_id": asset_id, "ingestion_id": "ing-eo-geometry-" + checksum[:20],
        "source_origin": "local_file", "original_filename": f"{geometry_id}.geojson",
        "stored_path": str(source_path), "source_url": source,
        "source_name": "source-backed EO AOI geometry", "detected_format": "geojson",
        "detected_mime": "application/geo+json", "format_confidence": 1.0,
        "sha256": source_checksum, "size_bytes": len(raw), "retrieved_at": now,
        "publication_date": published_at[:10] if published_at else None,
        "region_hint": "Ile-Balkhash", "status": "raw_saved",
        "metadata": {"geometry_id": geometry_id, "upstream_source_asset_id": source_asset_id,
                     "normalized_geometry_path": str(geometry_path),
                     "normalized_geometry_sha256": checksum,
                     "canonical_entity_id": record.canonical_entity_id,
                     "validation_status": record.validity, "identity_basis": record.identity_basis},
    }
    (manifest_root / f"{asset_id}.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def approve_geometry(geometry_id: str, *, reviewer: str, source_identity_checked: bool,
                     root: Path = REGISTRY_ROOT,
                     manifest_root: Path = MANIFEST_ROOT) -> GeometryValidationRecord:
    if not reviewer.strip() or not source_identity_checked:
        raise ValueError("HUMAN_IDENTITY_REVIEW_REQUIRED")
    record_path = root / f"{geometry_id}.validation.json"
    record = GeometryValidationRecord(**json.loads(record_path.read_text(encoding="utf-8")))
    if record.geometry_id != geometry_id or record.validity != "PENDING_REVIEW":
        raise ValueError("GEOMETRY_REVIEW_STATE_INVALID")
    geometry_path = root / f"{geometry_id}.geojson"
    raw = geometry_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != record.checksum_sha256:
        raise ValueError("GEOMETRY_CHECKSUM_MISMATCH")
    source_path = root / f"{geometry_id}.source.geojson"
    if hashlib.sha256(source_path.read_bytes()).hexdigest() != record.provenance["source_sha256"]:
        raise ValueError("GEOMETRY_SOURCE_CHECKSUM_MISMATCH")
    entity_iri = "https://aiforenergy.kz/id/entity/" + record.canonical_entity_id
    validate_aoi(entity_iri, json.loads(raw), record.source)
    approved = replace(record, validity="VALIDATED", reviewer=reviewer.strip(),
                       validation_notes=tuple(record.validation_notes) + ("source identity reviewed",))
    record_path.write_text(json.dumps(asdict(approved), ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_path = manifest_root / f"{record.source_asset_id}.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest.setdefault("metadata", {})["validation_status"] = "VALIDATED"
        manifest["metadata"]["reviewer"] = reviewer.strip()
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return approved


def load_validated_geometry(entity_iri: str, *, root: Path = REGISTRY_ROOT) -> CanonicalAOI | None:
    if not ENTITY_IRI.fullmatch(entity_iri) or not root.exists():
        return None
    matches: list[CanonicalAOI] = []
    for path in sorted(root.glob("geom-*.validation.json")):
        record = GeometryValidationRecord(**json.loads(path.read_text(encoding="utf-8")))
        if record.canonical_entity_id != entity_iri.rsplit("/", 1)[-1] or record.validity != "VALIDATED":
            continue
        raw = (root / f"{record.geometry_id}.geojson").read_bytes()
        if hashlib.sha256(raw).hexdigest() != record.checksum_sha256:
            raise ValueError("GEOMETRY_CHECKSUM_MISMATCH")
        source_path = root / f"{record.geometry_id}.source.geojson"
        if hashlib.sha256(source_path.read_bytes()).hexdigest() != record.provenance["source_sha256"]:
            raise ValueError("GEOMETRY_SOURCE_CHECKSUM_MISMATCH")
        aoi = validate_aoi(entity_iri, json.loads(raw), record.source)
        matches.append(CanonicalAOI(entity_iri, record.geometry_id, aoi.geometry, aoi.area_km2,
                                    f"source_asset:{record.source_asset_id};reviewer:{record.reviewer}"))
    if len(matches) > 1:
        raise ValueError("MULTIPLE_APPROVED_GEOMETRIES_REQUIRE_VERSION_SELECTION")
    return matches[0] if matches else None
