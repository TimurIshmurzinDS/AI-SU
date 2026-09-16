"""Canonical GraphDB polygon resolution; points and inferred buffers are forbidden."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from pyproj import Geod
from shapely import wkt
from shapely.errors import GEOSException
from shapely.geometry import box, mapping, shape

from backend.analytics import service as graph_service

ENTITY_IRI = re.compile(r"https://aiforenergy\.kz/id/entity/[A-Za-z0-9_-]+\Z")
MAX_AOI_KM2 = 5_000
MAX_RASTER_WINDOW_KM2 = 400


@dataclass(frozen=True)
class CanonicalAOI:
    entity_iri: str
    geometry_id: str
    geometry: dict
    area_km2: float
    provenance: str
    aoi_role: str = "PHYSICAL_GEOMETRY"
    limitations: tuple[str, ...] = ()


def validate_aoi(entity_iri: str, geometry: dict, provenance: str) -> CanonicalAOI:
    if not ENTITY_IRI.fullmatch(entity_iri):
        raise ValueError("INVALID_CANONICAL_ENTITY")
    polygon = shape(geometry)
    if polygon.geom_type not in ("Polygon", "MultiPolygon") or not polygon.is_valid or polygon.is_empty:
        raise ValueError("MISSING_GEOMETRY")
    # Pilot screening only; not a claim that this box is an authoritative basin boundary.
    west, south, east, north = polygon.bounds
    if west < 70 or east > 86 or south < 40 or north > 49:
        raise ValueError("OUTSIDE_PILOT_BOUNDS")
    area_km2 = abs(Geod(ellps="WGS84").geometry_area_perimeter(polygon)[0]) / 1_000_000
    if area_km2 <= 0 or area_km2 > MAX_AOI_KM2:
        raise ValueError("AOI_AREA_LIMIT")
    bbox_area_km2 = abs(Geod(ellps="WGS84").geometry_area_perimeter(
        box(west, south, east, north))[0]) / 1_000_000
    if bbox_area_km2 > MAX_RASTER_WINDOW_KM2:
        raise ValueError("AOI_RASTER_WINDOW_LIMIT")
    digest = hashlib.sha256(polygon.wkb).hexdigest()[:20]
    return CanonicalAOI(entity_iri, f"geom-{digest}", mapping(polygon), area_km2, provenance)


def resolve_canonical_aoi(entity_iri: str) -> CanonicalAOI:
    if not ENTITY_IRI.fullmatch(entity_iri):
        raise ValueError("INVALID_CANONICAL_ENTITY")
    from backend.gis.spatial_representations import (
        preferred_analysis_zone,
        preferred_physical_geometry,
    )
    from .geometry_registry import load_validated_geometry
    zone = preferred_analysis_zone(entity_iri)
    if zone:
        validated = validate_aoi(entity_iri, zone["geometry"], zone["spatial_id"])
        return CanonicalAOI(validated.entity_iri, validated.geometry_id,
                            validated.geometry, validated.area_km2,
                            zone["spatial_id"], "EO_ANALYSIS_ZONE",
                            (zone.get("interpretation") or "River corridor is not a shoreline",))
    physical = preferred_physical_geometry(entity_iri)
    if physical:
        if physical.get("entity_type") == "river":
            raise ValueError("MISSING_ANALYSIS_ZONE")
        if physical.get("geometry_type") in {"Polygon", "MultiPolygon"}:
            validated = validate_aoi(entity_iri, physical["geometry"], physical["spatial_id"])
            return CanonicalAOI(validated.entity_iri, validated.geometry_id,
                                validated.geometry, validated.area_km2, physical["spatial_id"])
    entity = graph_service.graph_entity(entity_iri)
    properties = entity.get("properties") or []
    if not properties:
        raise ValueError("CANONICAL_ENTITY_NOT_FOUND")
    asserted_types = {
        str(property_item.get("value") or "").rsplit("/", 1)[-1].rsplit("#", 1)[-1].casefold()
        for property_item in properties
        if str(property_item.get("predicate") or "").endswith("#type")
    }
    asserted_types.add(str(entity.get("type") or "").casefold())
    if "river" in asserted_types:
        raise ValueError("MISSING_ANALYSIS_ZONE")
    if not ({"reservoir", "lake"} & asserted_types):
        raise ValueError("CANONICAL_RESERVOIR_REQUIRED")
    registered = load_validated_geometry(entity_iri)
    if registered:
        return registered
    candidates = [(p["value"], p["predicate"]) for p in properties
                  if str(p.get("predicate", "")).endswith("asWKT") and isinstance(p.get("value"), str)]
    geometry_iris = [p["value"] for p in properties
                     if str(p.get("predicate", "")).endswith("hasGeometry")
                     and isinstance(p.get("value"), str)]
    for iri in geometry_iris[:3]:
        if not re.fullmatch(r"https://aiforenergy\.kz/id/(?:entity|geometry)/[A-Za-z0-9_-]+", iri):
            continue
        rows = graph_service.sparql(f"""SELECT ?wkt WHERE {{ <{iri}> <http://www.opengis.net/ont/geosparql#asWKT> ?wkt }} LIMIT 1""")
        candidates.extend((row.get("wkt"), iri) for row in rows if row.get("wkt"))
    for raw, source in candidates:
        try:
            text = str(raw)
            if text.startswith("<http://www.opengis.net/def/crs/OGC/1.3/CRS84>"):
                text = text.split(">", 1)[1].strip()
            polygon = wkt.loads(text)
            return validate_aoi(entity_iri, mapping(polygon), source)
        except (ValueError, TypeError, GEOSException):
            continue
    raise ValueError("MISSING_GEOMETRY")
