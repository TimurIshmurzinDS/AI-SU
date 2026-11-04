#!/usr/bin/env python3
"""Build the versioned Balkhash/Ili/delta analytical AOI registry.

This script is intentionally offline.  It consumes source snapshots already
present in the repository and records their upstream URLs and checksums.  The
Ramsar west-component polygon is an analytical approximation from the 12
published border control points; it is never labelled as an exact official
boundary.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pyogrio
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.eo.aoi_registry import (
    build_component,
    build_registry,
    clip_geometry,
    metric_buffer,
)

LAKE_SOURCE = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "spatial_representations" / "spatial-53750fa5dedb92481552da7c.json"
OSM_HYDROGRAPHY = ROOT / "backend" / "resources" / "kazakhstan-osm-named-hydrography.geojson"
COUNTRY_SOURCE = ROOT / "AI-For-Energy-parser" / "storage" / "publications" / "kazakhstan_water" / "administrative_boundaries.geojson"
OUTPUT_ROOT = ROOT / "backend" / "resources" / "open-water-aois"
REGISTRY_VERSION = "2026-10-21.1"

RAMSAR_SITE_URL = "https://rsis.ramsar.org/ris/2020?language=en"
RAMSAR_MAP_URL = "https://rsis.ramsar.org/RISapp/files/29585226/pictures/KZ2020map.pdf"
RAMSAR_MAP_SHA256 = "ac9f915dd834e5e0c81cfbe3f34dbc45f75a23b2da0a2b5eee4b6d1d99004849"
OSM_SNAPSHOT_SHA256 = "541d361274f10357a13c8a1b84243a5d924bdd27f3cc1b9b53fde1edb3905337"
COUNTRY_SOURCE_SHA256 = "00e4db5c5d562d54c50a4822a4b2c3f33d91b329ff4a5f3b0bb34e00dc493c30"


def _dms(degrees: int, minutes: int, seconds: float) -> float:
    return degrees + minutes / 60 + seconds / 3600


# Western component only.  Points are transcribed in published table order
# from KZ2020map.pdf.  Straight segments between control points are an
# approximation; the published map draws a more detailed dashed line.
RAMSAR_WEST_CONTROL_POINTS = [
    (_dms(75, 41, 3.486), _dms(46, 30, 38.129)),
    (_dms(75, 3, 25.362), _dms(46, 11, 0.121)),
    (_dms(74, 55, 18.504), _dms(45, 38, 36.398)),
    (_dms(75, 24, 49.253), _dms(45, 6, 55.189)),
    (_dms(75, 1, 31.977), _dms(45, 3, 0.382)),
    (_dms(74, 31, 28.235), _dms(45, 2, 43.531)),
    (_dms(74, 4, 10.466), _dms(45, 24, 32.963)),
    (_dms(74, 13, 49.292), _dms(45, 44, 59.445)),
    (_dms(74, 32, 41.531), _dms(46, 1, 42.412)),
    (_dms(74, 57, 25.620), _dms(46, 23, 48.778)),
    (_dms(75, 18, 57.792), _dms(46, 31, 55.458)),
    (_dms(75, 30, 30.990), _dms(46, 38, 7.365)),
]


def _country_geometry():
    frame = pyogrio.read_dataframe(COUNTRY_SOURCE)
    result = unary_union(frame.geometry)
    if result.geom_type not in {"Polygon", "MultiPolygon"} or result.is_empty:
        raise RuntimeError("KAZAKHSTAN_CARTOGRAPHIC_BOUNDARY_INVALID")
    return result


def _ili_relation_geometry():
    frame = pyogrio.read_dataframe(
        OSM_HYDROGRAPHY,
        bbox=(73, 43, 83, 47),
        columns=["id", "name", "name_ru", "name_kk", "name_en", "waterway", "osm_ref"],
    )
    match = frame[frame["osm_ref"].eq("relation/238679")]
    if len(match) != 1:
        raise RuntimeError("ILI_OSM_RELATION_NOT_UNIQUE")
    geometry = match.iloc[0].geometry
    if geometry.geom_type not in {"LineString", "MultiLineString"} or geometry.is_empty:
        raise RuntimeError("ILI_OSM_RELATION_GEOMETRY_INVALID")
    return geometry


def _polygonal(geometry):
    if geometry.geom_type in {"Polygon", "MultiPolygon"}:
        return geometry
    if isinstance(geometry, GeometryCollection):
        polygons = [item for item in geometry.geoms if item.geom_type in {"Polygon", "MultiPolygon"}]
        if polygons:
            return unary_union(polygons)
    raise RuntimeError("AOI_DERIVATION_DID_NOT_PRODUCE_POLYGON")


def _country_provenance() -> dict:
    return {
        "source_name": "geokz Kazakhstan ADM1 2024; upstream HDX COD-AB Kazakhstan 2024",
        "source_url": "https://github.com/arodionoff/geokz/tree/main/inst/shape",
        "source_sha256": COUNTRY_SOURCE_SHA256,
        "geometry_role": "CARTOGRAPHIC_ADMINISTRATIVE_BOUNDARY_NOT_LEGAL_FRONTIER",
        "clip_operation": "INTERSECTION_AFTER_METRIC_BUFFER",
    }


def build_registry_document() -> dict:
    lake_record = json.loads(LAKE_SOURCE.read_text(encoding="utf-8"))
    lake = shape(lake_record["geometry"])
    country = _country_geometry()

    lake_source = {
        "source_name": "OpenStreetMap Lake Balkhash relation; reviewed local source snapshot",
        "source_url": "https://www.openstreetmap.org/relation/19025268",
        "source_sha256": lake_record["source_checksum"],
        "retrieved_at": lake_record["retrieved_at"],
        "evidence_geometry_kind": "PHYSICAL_POLYGON",
        "source_feature_id": lake_record["source_feature_id"],
        "validation_status": lake_record["validation_status"],
    }
    lake_physical = build_component(
        component_id="balkhash-physical-reference-v1",
        object_scope="BALKHASH_LAKE",
        geometry_role="PHYSICAL_REFERENCE_GEOMETRY",
        geometry=mapping(lake),
        source=lake_source,
        method="Reviewed OSM waterbody polygon normalized to EPSG:4326; boundary coordinates are unchanged.",
        limitations=[
            "The reference polygon is a source snapshot, not the measured shoreline at every acquisition date.",
            "OpenStreetMap is a cartographic source and is not a legal or cadastral boundary.",
        ],
        complete_reference_geometry=True,
    )
    lake_search = build_component(
        component_id="balkhash-search-envelope-5km-v1",
        object_scope="BALKHASH_LAKE",
        geometry_role="SEARCH_ENVELOPE",
        geometry=metric_buffer(mapping(lake), 5_000),
        source={**lake_source, "evidence_geometry_kind": "BUFFER_DERIVED_FROM_PHYSICAL_POLYGON"},
        method="Five-kilometre local azimuthal-equidistant buffer around the versioned physical reference polygon.",
        limitations=[
            "This is a retrieval and classification envelope, not Lake Balkhash area.",
            "Water in neighbouring disconnected objects must be excluded by target-association rules before area aggregation.",
        ],
        complete_reference_geometry=False,
        analysis_policy={
            "target_association": "CONNECTED_TO_REFERENCE_SEED",
            "reference_component_id": "balkhash-physical-reference-v1",
            "reported_metric": "associated_surface_water_area",
        },
    )

    ili_line = _ili_relation_geometry().intersection(country)
    ili_corridor = _polygonal(shape(clip_geometry(metric_buffer(mapping(ili_line), 1_500), mapping(country))))
    river = build_component(
        component_id="ili-kazakhstan-search-corridor-1.5km-v1",
        object_scope="ILI_KAZAKHSTAN_RIVER",
        geometry_role="SEARCH_ENVELOPE",
        geometry=mapping(ili_corridor),
        source={
            "source_name": "OpenStreetMap Ili river relation in named Kazakhstan hydrography snapshot",
            "source_url": "https://www.openstreetmap.org/relation/238679",
            "source_sha256": OSM_SNAPSHOT_SHA256,
            "retrieved_at": "2026-10-20T19:22:23Z",
            "evidence_geometry_kind": "LINE_DERIVED_CORRIDOR",
            "source_feature_id": "relation/238679",
        },
        method="Ili relation linework clipped to the Kazakhstan cartographic boundary, buffered 1.5 km in a local metric CRS, then clipped again.",
        limitations=[
            "The corridor is a search envelope and is not a mapped river bank or a legal river boundary.",
            "OSM relation completeness and line placement require comparison with ministry hydrography before operational publication.",
            "Area measured inside this corridor is corridor water surface, not the geometric area of the river line.",
        ],
        complete_reference_geometry=False,
        country_clip=_country_provenance(),
        analysis_policy={
            "target_association": "ALL_CLASSIFIED_WATER_WITHIN_AOI",
            "reported_metric": "surface_water_area_within_corridor",
        },
    )

    ramsar_west = Polygon(RAMSAR_WEST_CONTROL_POINTS)
    delta_candidate = _polygonal(ramsar_west.intersection(country).difference(lake))
    delta = build_component(
        component_id="ili-delta-ramsar-west-analytical-envelope-v1",
        object_scope="ILI_DELTA",
        geometry_role="ANALYTICAL_BOUNDARY",
        geometry=mapping(delta_candidate),
        source={
            "source_name": "Ramsar Site 2020 published map border-control table, western component",
            "source_url": RAMSAR_MAP_URL,
            "source_sha256": RAMSAR_MAP_SHA256,
            "retrieved_at": "2026-10-21T00:00:00Z",
            "evidence_geometry_kind": "CONTROL_POINTS_DERIVED_POLYGON",
            "official_site_page": RAMSAR_SITE_URL,
            "official_site_id": 2020,
            "official_reported_site_area_km2": 9766.303,
            "official_polygon_publicly_available": False,
            "control_point_ids": list(range(1, 13)),
            "control_points_wgs84": [list(point) for point in RAMSAR_WEST_CONTROL_POINTS],
        },
        method="Straight-edge polygon through official map control points 1-12, clipped to Kazakhstan; the versioned Balkhash physical polygon is subtracted to separate delta wetlands from the lake target.",
        limitations=[
            "This analytical envelope is not an exact official boundary: the public RSIS and Protected Planet services expose this site as point-only, and the published map line is more detailed than its control-point table.",
            "The Ramsar site covers both the Ili delta and South Lake Balkhash; subtracting the versioned lake polygon is an explicit analytical separation, not an official delineation of the delta.",
            "Straight segments between twelve control points underrepresent the published site's detailed perimeter and must be replaced if the ministry supplies authoritative delta GIS data.",
        ],
        complete_reference_geometry=False,
        country_clip=_country_provenance(),
        analysis_policy={
            "target_association": "ALL_CLASSIFIED_WATER_WITHIN_AOI",
            "reported_metric": "surface_water_area_within_analytical_delta_envelope",
        },
    )
    result = build_registry(
        [lake_physical, lake_search, river, delta],
        registry_version=REGISTRY_VERSION,
    )
    result["generated_from"] = {
        "lake_source_path": str(LAKE_SOURCE.relative_to(ROOT)).replace("\\", "/"),
        "ili_source_path": str(OSM_HYDROGRAPHY.relative_to(ROOT)).replace("\\", "/"),
        "country_source_path": str(COUNTRY_SOURCE.relative_to(ROOT)).replace("\\", "/"),
    }
    result["publication_state"] = "REFERENCE_AOI_READY_FOR_COMPUTATION_NOT_A_MEASURED_RESULT"
    return result


def as_feature_collection(registry: dict) -> dict:
    features = []
    for component in registry["components"]:
        properties = {key: value for key, value in component.items() if key != "geometry"}
        features.append({"type": "Feature", "properties": properties, "geometry": component["geometry"]})
    return {
        "type": "FeatureCollection",
        "schema": registry["schema"],
        "registry_version": registry["registry_version"],
        "components_sha256": registry["components_sha256"],
        "features": features,
    }


def as_compact_manifest(registry: dict, *, geojson_name: str) -> dict:
    result = {key: value for key, value in registry.items() if key != "components"}
    result["components"] = []
    for component in registry["components"]:
        summary = {key: value for key, value in component.items() if key != "geometry"}
        summary["geometry_ref"] = f"{geojson_name}#{component['component_id']}"
        result["components"].append(summary)
    return result


def write_outputs(output_root: Path = OUTPUT_ROOT) -> tuple[Path, Path]:
    registry = build_registry_document()
    output_root.mkdir(parents=True, exist_ok=True)
    manifest_path = output_root / "aoi-registry-v1.json"
    geojson_path = output_root / "aoi-registry-v1.geojson"
    manifest = as_compact_manifest(registry, geojson_name=geojson_path.name)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    geojson_path.write_text(json.dumps(as_feature_collection(registry), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return manifest_path, geojson_path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", type=Path, default=OUTPUT_ROOT)
    args = parser.parse_args()
    manifest, geojson = write_outputs(args.output_root)
    print(json.dumps({"status": "PASS", "manifest": str(manifest), "geojson": str(geojson)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
